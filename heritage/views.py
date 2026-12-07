from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date

from accounts.decorators import role_required
from accounts.models import User

from .analytics import build_visitation_analytics
from .forms import DistrictForm, HeritageCategoryForm, HeritageSiteForm, VisitationLogForm
from .models import District, HeritageCategory, HeritageSite, VisitationLog


def _clean_query_text(raw):
    """Strip NUL bytes and outer whitespace from GET query parameters (ISS-09)."""
    return (raw or "").replace("\x00", "").strip()


def _safe_positive_int(raw):
    """Parse strictly ASCII positive integers from query params without crashing on superscripts (ISS-08)."""
    cleaned = _clean_query_text(raw)
    if cleaned and cleaned.isascii() and cleaned.isdigit():
        try:
            val = int(cleaned)
            return val if val > 0 else None
        except ValueError:
            return None
    return None


def _safe_parse_date(raw):
    """Parse YYYY-MM-DD safely without raising ValueError on impossible calendar dates (ISS-07)."""
    cleaned = _clean_query_text(raw)
    if not cleaned:
        return None
    try:
        return parse_date(cleaned)
    except ValueError:
        return None


def landing_view(request):
    """Public WanderInsight landing page with live published landmark showcase and corridor analytics."""
    published_sites = (
        HeritageSite.objects.filter(is_published=True)
        .select_related("district", "category")
        .prefetch_related("preservation_tags")
        .annotate(
            total_visitors_sum=Coalesce(Sum("visitation_logs__total_visitors"), 0),
            logs_recorded=Count("visitation_logs", distinct=True),
        )
        .order_by("-total_visitors_sum", "name")
    )
    featured_sites = list(published_sites[:6])
    public_logs = VisitationLog.objects.filter(site__is_published=True)
    analytics = build_visitation_analytics(public_logs)

    district_filters = list(
        District.objects.filter(sites__is_published=True)
        .distinct()
        .order_by("name")
    )

    context = {
        "featured_sites": featured_sites,
        "district_filters": district_filters,
        "published_site_count": published_sites.count(),
        "district_count": District.objects.count(),
        "category_count": HeritageCategory.objects.count(),
        "curator_count": User.objects.filter(role=User.Role.CURATOR).count(),
        "analytics": analytics,
    }
    return render(request, "landing.html", context)


@login_required
def site_list(request):
    """Role-aware Heritage Site Registry with search, taxonomy filters, and visitor totals (SDD F-02)."""
    user = request.user
    if user.is_admin_role:
        scope = request.GET.get("scope", "all")
        if scope == "mine":
            sites_qs = HeritageSite.objects.filter(created_by=user)
        else:
            scope = "all"
            sites_qs = HeritageSite.objects.all()
    elif user.is_curator:
        scope = request.GET.get("scope", "mine")
        if scope == "catalog":
            sites_qs = HeritageSite.objects.filter(Q(is_published=True) | Q(created_by=user))
        else:
            scope = "mine"
            sites_qs = HeritageSite.objects.filter(created_by=user)
    else:
        scope = "catalog"
        sites_qs = HeritageSite.objects.filter(is_published=True)

    sites_qs = (
        sites_qs.select_related("district", "category", "created_by")
        .prefetch_related("preservation_tags")
        .annotate(
            all_time_visitors=Coalesce(Sum("visitation_logs__total_visitors"), 0),
            log_count=Count("visitation_logs", distinct=True),
        )
    )

    q = _clean_query_text(request.GET.get("q"))
    district_id = _clean_query_text(request.GET.get("district"))
    category_id = _clean_query_text(request.GET.get("category"))
    status = _clean_query_text(request.GET.get("status"))

    if q:
        sites_qs = sites_qs.filter(
            Q(name__icontains=q)
            | Q(municipality__icontains=q)
            | Q(custodian_organization__icontains=q)
            | Q(historical_overview__icontains=q)
        )
    parsed_district_id = _safe_positive_int(district_id)
    if parsed_district_id is not None:
        sites_qs = sites_qs.filter(district_id=parsed_district_id)
    parsed_category_id = _safe_positive_int(category_id)
    if parsed_category_id is not None:
        sites_qs = sites_qs.filter(category_id=parsed_category_id)
    if status in dict(HeritageSite.PreservationStatus.choices):
        sites_qs = sites_qs.filter(preservation_status=status)

    paginator = Paginator(sites_qs.order_by("name", "id"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    sites = list(page_obj.object_list)
    for site in sites:
        site.user_can_manage = site.can_manage(user)

    query_params = request.GET.copy()
    query_params.pop("page", None)

    context = {
        "sites": sites,
        "page_obj": page_obj,
        "querystring": query_params.urlencode(),
        "scope": scope,
        "q": q,
        "selected_district": district_id,
        "selected_category": category_id,
        "selected_status": status,
        "districts": District.objects.all(),
        "categories": HeritageCategory.objects.all(),
        "status_choices": HeritageSite.PreservationStatus.choices,
        "my_site_count": HeritageSite.objects.filter(created_by=user).count()
        if (user.is_curator or user.is_admin_role)
        else 0,
        "published_site_count": HeritageSite.objects.filter(is_published=True).count(),
        "total_site_count": HeritageSite.objects.count(),
    }
    return render(request, "heritage/site_list.html", context)


@login_required
def site_detail(request, slug):
    """Detailed profile view for a Heritage Site with live visitation analytics and logs."""
    site = get_object_or_404(
        HeritageSite.objects.select_related("district", "category", "created_by").prefetch_related(
            "preservation_tags"
        ),
        slug=slug,
    )
    can_manage = site.can_manage(request.user)
    if not site.is_published and not can_manage:
        messages.error(request, "You do not have permission to view this unpublished heritage site.")
        return redirect("heritage:site_list")

    logs_qs = site.visitation_logs.select_related("recorded_by").all()
    analytics = build_visitation_analytics(logs_qs)
    logs_page = Paginator(logs_qs, 15).get_page(request.GET.get("page"))
    recent_logs = list(logs_page.object_list)
    for log in recent_logs:
        log.user_can_manage = log.can_manage(request.user)

    context = {
        "site": site,
        "can_manage": can_manage,
        "analytics": analytics,
        "recent_logs": recent_logs,
        "page_obj": logs_page,
    }
    return render(request, "heritage/site_detail.html", context)


@role_required(User.Role.CURATOR, User.Role.ADMIN)
def site_create(request):
    """Register a new Heritage Site linked to the authenticated Curator/Admin."""
    if request.method == "POST":
        form = HeritageSiteForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                with transaction.atomic():
                    site = form.save(commit=False)
                    site.created_by = request.user
                    site.save()
                    form.save_m2m()
            except IntegrityError:
                messages.error(
                    request,
                    "A heritage site with this name already exists in the selected district.",
                )
            else:
                messages.success(
                    request,
                    f'Heritage site "{site.name}" has been registered in {site.district.name}.',
                )
                return redirect("heritage:site_detail", slug=site.slug)
        else:
            messages.error(request, "Please correct the highlighted validation errors below.")
    else:
        form = HeritageSiteForm()

    return render(
        request,
        "heritage/site_form.html",
        {
            "form": form,
            "is_edit": False,
        },
    )


@role_required(User.Role.CURATOR, User.Role.ADMIN)
def site_update(request, slug):
    """Update an existing Heritage Site; Curators can only modify their own records."""
    site = get_object_or_404(HeritageSite, slug=slug)
    if not site.can_manage(request.user):
        messages.error(request, "You can only edit heritage sites that you registered.")
        if not site.is_published:
            return redirect("heritage:site_list")
        return redirect("heritage:site_detail", slug=site.slug)

    if request.method == "POST":
        form = HeritageSiteForm(request.POST, request.FILES, instance=site)
        if form.is_valid():
            try:
                with transaction.atomic():
                    updated_site = form.save()
            except IntegrityError:
                messages.error(
                    request,
                    "Could not save changes because a heritage site with that name already exists in this district.",
                )
            else:
                messages.success(request, f'Changes to "{updated_site.name}" have been saved.')
                return redirect("heritage:site_detail", slug=updated_site.slug)
        else:
            messages.error(request, "Please correct the highlighted validation errors below.")
    else:
        form = HeritageSiteForm(instance=site)

    return render(
        request,
        "heritage/site_form.html",
        {
            "form": form,
            "site": site,
            "is_edit": True,
        },
    )


@role_required(User.Role.CURATOR, User.Role.ADMIN)
def site_delete(request, slug):
    """Confirm and delete a Heritage Site; Curators can only delete their own records."""
    site = get_object_or_404(
        HeritageSite.objects.select_related("district", "category", "created_by"),
        slug=slug,
    )
    if not site.can_manage(request.user):
        messages.error(request, "You can only delete heritage sites that you registered.")
        if not site.is_published:
            return redirect("heritage:site_list")
        return redirect("heritage:site_detail", slug=site.slug)

    if request.method == "POST":
        site_name = site.name
        with transaction.atomic():
            site.delete()
        messages.success(request, f'Heritage site "{site_name}" has been removed from the registry.')
        return redirect("heritage:site_list")

    return render(request, "heritage/site_confirm_delete.html", {"site": site})


@role_required(User.Role.CURATOR, User.Role.ADMIN)
def log_list(request):
    """List daily visitation logs scoped to Curator's own sites or all sites for Administrators."""
    user = request.user
    if user.is_admin_role:
        logs_qs = VisitationLog.objects.select_related("site", "site__district", "recorded_by").all()
        available_sites = HeritageSite.objects.all()
    else:
        logs_qs = VisitationLog.objects.select_related("site", "site__district", "recorded_by").filter(
            site__created_by=user
        )
        available_sites = HeritageSite.objects.filter(created_by=user)

    site_id = _clean_query_text(request.GET.get("site"))
    weather = _clean_query_text(request.GET.get("weather"))
    date_from = _clean_query_text(request.GET.get("date_from"))
    date_to = _clean_query_text(request.GET.get("date_to"))

    parsed_site_id = _safe_positive_int(site_id)
    if parsed_site_id is not None:
        logs_qs = logs_qs.filter(site_id=parsed_site_id)
    if weather in dict(VisitationLog.WeatherCondition.choices):
        logs_qs = logs_qs.filter(weather_condition=weather)

    parsed_from = None
    parsed_to = None
    if date_from:
        parsed_from = _safe_parse_date(date_from)
        if parsed_from is None:
            messages.warning(request, "Invalid 'From Date' filter ignored. Use YYYY-MM-DD format.")
            date_from = ""
        else:
            logs_qs = logs_qs.filter(visit_date__gte=parsed_from)
    if date_to:
        parsed_to = _safe_parse_date(date_to)
        if parsed_to is None:
            messages.warning(request, "Invalid 'To Date' filter ignored. Use YYYY-MM-DD format.")
            date_to = ""
        else:
            logs_qs = logs_qs.filter(visit_date__lte=parsed_to)
    if parsed_from and parsed_to and parsed_from > parsed_to:
        messages.warning(request, "Start date cannot be later than end date.")

    analytics = build_visitation_analytics(logs_qs)
    page_obj = Paginator(logs_qs, 25).get_page(request.GET.get("page"))
    logs = list(page_obj.object_list)
    for log in logs:
        log.user_can_manage = log.can_manage(user)

    query_params = request.GET.copy()
    query_params.pop("page", None)

    return render(
        request,
        "heritage/log_list.html",
        {
            "logs": logs,
            "page_obj": page_obj,
            "querystring": query_params.urlencode(),
            "analytics": analytics,
            "available_sites": available_sites,
            "weather_choices": VisitationLog.WeatherCondition.choices,
            "selected_site": site_id,
            "selected_weather": weather,
            "date_from": date_from,
            "date_to": date_to,
        },
    )


@role_required(User.Role.CURATOR, User.Role.ADMIN)
def log_create(request, slug=None):
    """Record a new daily VisitationLog enforcing BR-01, BR-04, and Curator site ownership."""
    locked_site = None
    if slug is not None:
        locked_site = get_object_or_404(HeritageSite, slug=slug)
        if not locked_site.can_manage(request.user):
            messages.error(request, "You can only log visitation for heritage sites that you manage.")
            if not locked_site.is_published:
                return redirect("heritage:site_list")
            return redirect("heritage:site_detail", slug=locked_site.slug)

    manageable_sites = (
        HeritageSite.objects.all()
        if request.user.is_admin_role
        else HeritageSite.objects.filter(created_by=request.user)
    )
    if not manageable_sites.exists():
        messages.info(
            request,
            "Register a heritage site under your custodianship first before recording daily visitation.",
        )
        return redirect("heritage:site_create")

    if request.method == "POST":
        form = VisitationLogForm(request.POST, user=request.user, locked_site=locked_site)
        if form.is_valid():
            try:
                with transaction.atomic():
                    log = form.save(commit=False)
                    log.recorded_by = request.user
                    log.save()
            except IntegrityError:
                messages.error(
                    request,
                    "A visitation log for this site and date already exists (BR-04), or violated a data constraint.",
                )
            else:
                if log.total_visitors > log.site.daily_capacity:
                    messages.warning(
                        request,
                        f'Recorded {log.total_visitors} visitors, exceeding {log.site.name}\'s '
                        f'recommended daily conservation capacity ({log.site.daily_capacity}).',
                    )
                messages.success(
                    request,
                    f'Visitation log saved for "{log.site.name}" ({log.visit_date:%b %d, %Y} · {log.total_visitors} visitors).',
                )
                return redirect("heritage:site_detail", slug=log.site.slug)
        else:
            messages.error(request, "Please resolve the visitation validation errors below.")
    else:
        form = VisitationLogForm(user=request.user, locked_site=locked_site)

    return render(
        request,
        "heritage/log_form.html",
        {
            "form": form,
            "locked_site": locked_site,
            "is_edit": False,
        },
    )


@role_required(User.Role.CURATOR, User.Role.ADMIN)
def log_update(request, pk):
    """Update an existing VisitationLog; restricted to managing Curator or Administrator."""
    log = get_object_or_404(VisitationLog.objects.select_related("site", "recorded_by"), pk=pk)
    if not log.can_manage(request.user):
        messages.error(request, "You do not have permission to edit that visitation log.")
        if not log.site.is_published:
            return redirect("heritage:log_list")
        return redirect("heritage:site_detail", slug=log.site.slug)

    if request.method == "POST":
        form = VisitationLogForm(request.POST, instance=log, user=request.user)
        if form.is_valid():
            try:
                with transaction.atomic():
                    updated_log = form.save()
            except IntegrityError:
                messages.error(
                    request,
                    "Could not update visitation log due to a duplicate site/date entry (BR-04) or data constraint.",
                )
            else:
                if updated_log.total_visitors > updated_log.site.daily_capacity:
                    messages.warning(
                        request,
                        f'Recorded {updated_log.total_visitors} visitors, exceeding {updated_log.site.name}\'s '
                        f'recommended daily conservation capacity ({updated_log.site.daily_capacity}).',
                    )
                messages.success(
                    request,
                    f'Visitation log for "{updated_log.site.name}" ({updated_log.visit_date:%b %d, %Y}) updated.',
                )
                return redirect("heritage:site_detail", slug=updated_log.site.slug)
        else:
            messages.error(request, "Please resolve the visitation validation errors below.")
    else:
        form = VisitationLogForm(instance=log, user=request.user)

    return render(
        request,
        "heritage/log_form.html",
        {
            "form": form,
            "log": log,
            "locked_site": log.site,
            "is_edit": True,
        },
    )


@role_required(User.Role.CURATOR, User.Role.ADMIN)
def log_delete(request, pk):
    """Confirm and delete a VisitationLog; restricted to managing Curator or Administrator."""
    log = get_object_or_404(VisitationLog.objects.select_related("site", "recorded_by"), pk=pk)
    if not log.can_manage(request.user):
        messages.error(request, "You do not have permission to delete that visitation log.")
        if not log.site.is_published:
            return redirect("heritage:log_list")
        return redirect("heritage:site_detail", slug=log.site.slug)

    if request.method == "POST":
        site_slug = log.site.slug
        site_name = log.site.name
        log_date = log.visit_date
        with transaction.atomic():
            log.delete()
        messages.success(
            request,
            f'Visitation log for "{site_name}" on {log_date:%b %d, %Y} has been deleted.',
        )
        return redirect("heritage:site_detail", slug=site_slug)

    return render(request, "heritage/log_confirm_delete.html", {"log": log})


@role_required(User.Role.ADMIN)
def taxonomy_manage(request):
    """Administrator governance view to inspect and add Districts and Heritage Categories."""
    district_form = DistrictForm(prefix="dist")
    category_form = HeritageCategoryForm(prefix="cat")

    if request.method == "POST":
        form_kind = request.POST.get("form_kind")
        if form_kind == "district":
            district_form = DistrictForm(request.POST, prefix="dist")
            if district_form.is_valid():
                try:
                    with transaction.atomic():
                        district = district_form.save()
                except IntegrityError:
                    messages.error(request, "A district with that name already exists.")
                else:
                    messages.success(request, f'District "{district.name}" added to taxonomy.')
                    return redirect("heritage:taxonomy_manage")
            else:
                messages.error(request, "Could not add district. Please fix the errors below.")
        elif form_kind == "category":
            category_form = HeritageCategoryForm(request.POST, prefix="cat")
            if category_form.is_valid():
                try:
                    with transaction.atomic():
                        cat = category_form.save()
                except IntegrityError:
                    messages.error(request, "A heritage category with that code or name already exists.")
                else:
                    messages.success(request, f'Heritage category "{cat.name}" added to taxonomy.')
                    return redirect("heritage:taxonomy_manage")
            else:
                messages.error(request, "Could not add category. Please fix the errors below.")
        else:
            messages.error(request, "Invalid taxonomy action requested.")

    districts = District.objects.annotate(site_count=Count("sites")).order_by("name")
    categories = HeritageCategory.objects.annotate(site_count=Count("sites")).order_by("name")
    return render(
        request,
        "heritage/taxonomy_manage.html",
        {
            "districts": districts,
            "categories": categories,
            "district_form": district_form,
            "category_form": category_form,
        },
    )
