from datetime import timedelta
from decimal import Decimal
import io
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import Client, RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.forms import ProfileForm, RegistrationForm
from accounts.models import User
from wanderinsight.views import custom_403, custom_500, custom_csrf_failure

from .forms import HeritageSiteForm
from .models import District, HeritageCategory, HeritageSite, PreservationTag, VisitationLog


class HeritageSiteRegistryTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_gov",
            email="admin@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.ADMIN,
        )
        self.curator_a = User.objects.create_user(
            username="curator_ana",
            email="ana@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
            first_name="Ana",
            last_name="Reyes",
        )
        self.curator_b = User.objects.create_user(
            username="curator_ben",
            email="ben@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
            first_name="Ben",
            last_name="Cruz",
        )
        self.viewer = User.objects.create_user(
            username="viewer_user",
            email="viewer@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.VIEWER,
        )

        self.district = District.objects.create(
            name="Old Downtown Cebu",
            zone=District.Zone.METRO_CEBU,
            description="Historic colonial core of Cebu City.",
        )
        self.category = HeritageCategory.objects.create(
            code="FORTIFICATION",
            name="Colonial Fortification",
            description="Spanish-era defensive structures and bastions.",
        )
        self.tag_nhcp = PreservationTag.objects.create(
            code="NHCP_LANDMARK",
            name="NHCP National Historical Landmark",
        )

        self.site_a = HeritageSite.objects.create(
            name="Fuerza de San Pedro",
            district=self.district,
            category=self.category,
            created_by=self.curator_a,
            municipality="Cebu City",
            established_year=1565,
            latitude=Decimal("10.29250"),
            longitude=Decimal("123.90580"),
            preservation_status=HeritageSite.PreservationStatus.WELL_PRESERVED,
            daily_capacity=800,
            entry_fee=Decimal("30.00"),
            custodian_organization="Cebu City Tourism Commission",
            historical_overview="Triangular bastion fort founded under Miguel Lopez de Legazpi overlooking Cebu harbor.",
            is_published=True,
        )
        self.site_a.preservation_tags.add(self.tag_nhcp)

    def test_anonymous_users_redirected_to_login(self):
        for url in [
            reverse("heritage:site_list"),
            reverse("heritage:site_create"),
            reverse("heritage:site_detail", args=[self.site_a.slug]),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn(reverse("accounts:login"), resp.url)

    def test_viewer_can_browse_published_sites_but_cannot_mutate(self):
        self.client.login(username="viewer_user", password="StrongPassword123!")
        list_resp = self.client.get(reverse("heritage:site_list"))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Fuerza de San Pedro")

        create_resp = self.client.get(reverse("heritage:site_create"))
        self.assertEqual(create_resp.status_code, 302)
        edit_resp = self.client.get(reverse("heritage:site_update", args=[self.site_a.slug]))
        self.assertEqual(edit_resp.status_code, 302)
        del_resp = self.client.post(reverse("heritage:site_delete", args=[self.site_a.slug]))
        self.assertEqual(del_resp.status_code, 302)
        self.assertTrue(HeritageSite.objects.filter(pk=self.site_a.pk).exists())

    def test_curator_can_create_edit_and_delete_own_site_with_m2m_tags(self):
        self.client.login(username="curator_ana", password="StrongPassword123!")
        resp = self.client.post(
            reverse("heritage:site_create"),
            {
                "name": "Casa Gorordo Museum",
                "district": self.district.id,
                "category": self.category.id,
                "municipality": "Cebu City",
                "established_year": 1850,
                "preservation_status": HeritageSite.PreservationStatus.WELL_PRESERVED,
                "latitude": "10.29830",
                "longitude": "123.90460",
                "daily_capacity": 250,
                "entry_fee": "120.00",
                "custodian_organization": "Ramon Aboitiz Foundation Inc.",
                "preservation_tags": [self.tag_nhcp.id],
                "historical_overview": "Mid-19th century balay na tisa lifestyle museum in the Parian district.",
                "is_published": "on",
            },
        )
        self.assertEqual(resp.status_code, 302)
        created = HeritageSite.objects.get(name="Casa Gorordo Museum")
        self.assertEqual(created.created_by, self.curator_a)
        self.assertIn(self.tag_nhcp, created.preservation_tags.all())

        # Update own site
        edit_resp = self.client.post(
            reverse("heritage:site_update", args=[created.slug]),
            {
                "name": "Casa Gorordo Museum",
                "district": self.district.id,
                "category": self.category.id,
                "municipality": "Cebu City",
                "established_year": 1850,
                "preservation_status": HeritageSite.PreservationStatus.RESTORATION_ONGOING,
                "latitude": "10.29830",
                "longitude": "123.90460",
                "daily_capacity": 300,
                "entry_fee": "120.00",
                "custodian_organization": "Ramon Aboitiz Foundation Inc.",
                "preservation_tags": [self.tag_nhcp.id],
                "historical_overview": "Mid-19th century balay na tisa lifestyle museum in the Parian district.",
                "is_published": "on",
            },
        )
        self.assertEqual(edit_resp.status_code, 302)
        created.refresh_from_db()
        self.assertEqual(created.daily_capacity, 300)

        # Delete own site
        del_resp = self.client.post(reverse("heritage:site_delete", args=[created.slug]))
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(HeritageSite.objects.filter(pk=created.pk).exists())

    def test_curator_cannot_edit_or_delete_other_curators_site(self):
        self.client.login(username="curator_ben", password="StrongPassword123!")
        edit_resp = self.client.post(
            reverse("heritage:site_update", args=[self.site_a.slug]),
            {"name": "Tampered Name"},
        )
        self.assertRedirects(edit_resp, reverse("heritage:site_detail", args=[self.site_a.slug]))
        self.site_a.refresh_from_db()
        self.assertEqual(self.site_a.name, "Fuerza de San Pedro")

        del_resp = self.client.post(reverse("heritage:site_delete", args=[self.site_a.slug]))
        self.assertRedirects(del_resp, reverse("heritage:site_detail", args=[self.site_a.slug]))
        self.assertTrue(HeritageSite.objects.filter(pk=self.site_a.pk).exists())

    def test_unpublished_draft_hidden_from_other_curators_and_viewers(self):
        self.site_a.is_published = False
        self.site_a.save()

        self.client.login(username="curator_ben", password="StrongPassword123!")
        resp = self.client.get(reverse("heritage:site_detail", args=[self.site_a.slug]))
        self.assertRedirects(resp, reverse("heritage:site_list"))

        self.client.login(username="admin_gov", password="StrongPassword123!")
        admin_resp = self.client.get(reverse("heritage:site_detail", args=[self.site_a.slug]))
        self.assertEqual(admin_resp.status_code, 200)

    def test_site_validation_rejects_out_of_bounds_coordinates_and_duplicate_name(self):
        self.client.login(username="curator_ana", password="StrongPassword123!")
        resp = self.client.post(
            reverse("heritage:site_create"),
            {
                "name": "Fuerza de San Pedro",  # duplicate in same district
                "district": self.district.id,
                "category": self.category.id,
                "municipality": "Cebu City",
                "established_year": 1400,  # invalid (< 1500)
                "preservation_status": HeritageSite.PreservationStatus.WELL_PRESERVED,
                "latitude": "14.59950",  # Manila, outside Cebu bounds
                "longitude": "120.98420",
                "daily_capacity": 5,
                "entry_fee": "0.00",
                "historical_overview": "Too short",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "already registered")
        self.assertContains(resp, "Cebu province bounds")
        self.assertContains(resp, "at least 30 characters")



class VisitationLogVerticalSliceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_gov",
            email="admin@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.ADMIN,
        )
        self.curator_a = User.objects.create_user(
            username="curator_ana",
            email="ana@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
        )
        self.curator_b = User.objects.create_user(
            username="curator_ben",
            email="ben@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
        )
        self.viewer = User.objects.create_user(
            username="viewer_user",
            email="viewer@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.VIEWER,
        )

        self.district = District.objects.create(
            name="Old Downtown Cebu",
            zone=District.Zone.METRO_CEBU,
        )
        self.category = HeritageCategory.objects.create(
            code="COLONIAL_CHURCH",
            name="Spanish Colonial Church",
        )
        self.site_a = HeritageSite.objects.create(
            name="Basilica Minore del Santo Niño",
            district=self.district,
            category=self.category,
            created_by=self.curator_a,
            municipality="Cebu City",
            established_year=1565,
            latitude=Decimal("10.29420"),
            longitude=Decimal("123.90210"),
            daily_capacity=3000,
            entry_fee=Decimal("0.00"),
            historical_overview="Oldest Roman Catholic church in the Philippines built with coral stone.",
        )
        self.site_b = HeritageSite.objects.create(
            name="Mactan Liberty Shrine",
            district=self.district,
            category=self.category,
            created_by=self.curator_b,
            municipality="Lapu-Lapu City",
            established_year=1969,
            latitude=Decimal("10.31110"),
            longitude=Decimal("124.01520"),
            daily_capacity=1200,
            entry_fee=Decimal("0.00"),
            historical_overview="Bayfront historical shrine commemorating the 1521 Battle of Mactan.",
        )
        self.today = timezone.localdate()

    def test_curator_full_visitation_log_crud_and_live_dashboard_metrics(self):
        self.client.login(username="curator_ana", password="StrongPassword123!")
        create_resp = self.client.post(
            reverse("heritage:site_log_create", args=[self.site_a.slug]),
            {
                "site": self.site_a.id,
                "visit_date": self.today.isoformat(),
                "local_visitors": 200,
                "domestic_visitors": 120,
                "foreign_visitors": 80,
                "total_visitors": 400,
                "weather_condition": VisitationLog.WeatherCondition.SUNNY,
                "special_event": "Heritage Guided Tour",
                "remarks": "Smooth visitor flow.",
            },
        )
        self.assertRedirects(create_resp, reverse("heritage:site_detail", args=[self.site_a.slug]))
        log = VisitationLog.objects.get(site=self.site_a, visit_date=self.today)
        self.assertEqual(log.recorded_by, self.curator_a)
        self.assertEqual(log.total_visitors, 400)

        # Dashboard reflects SQL SUM()
        dash_resp = self.client.get(reverse("accounts:curator_dashboard"))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertEqual(dash_resp.context["analytics"]["total_visitors"], 400)

        # Update log
        upd_resp = self.client.post(
            reverse("heritage:log_update", args=[log.pk]),
            {
                "site": self.site_a.id,
                "visit_date": self.today.isoformat(),
                "local_visitors": 250,
                "domestic_visitors": 150,
                "foreign_visitors": 100,
                "total_visitors": 500,
                "weather_condition": VisitationLog.WeatherCondition.PARTLY_CLOUDY,
                "special_event": "Updated Tour",
                "remarks": "Afternoon surge.",
            },
        )
        self.assertRedirects(upd_resp, reverse("heritage:site_detail", args=[self.site_a.slug]))
        log.refresh_from_db()
        self.assertEqual(log.total_visitors, 500)

        # Delete log
        del_resp = self.client.post(reverse("heritage:log_delete", args=[log.pk]))
        self.assertRedirects(del_resp, reverse("heritage:site_detail", args=[self.site_a.slug]))
        self.assertFalse(VisitationLog.objects.filter(pk=log.pk).exists())

    def test_br01_demographic_sum_mismatch_and_future_date_rejected(self):
        self.client.login(username="curator_ana", password="StrongPassword123!")
        future_day = (self.today + timedelta(days=2)).isoformat()
        resp = self.client.post(
            reverse("heritage:log_create"),
            {
                "site": self.site_a.id,
                "visit_date": future_day,
                "local_visitors": 100,
                "domestic_visitors": 50,
                "foreign_visitors": 25,
                "total_visitors": 999,  # violates BR-01 (175 != 999)
                "weather_condition": VisitationLog.WeatherCondition.SUNNY,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Demographic sum mismatch (BR-01)")
        self.assertContains(resp, "cannot be in the future")
        self.assertEqual(VisitationLog.objects.count(), 0)

    def test_br04_duplicate_site_and_date_rejected(self):
        VisitationLog.objects.create(
            site=self.site_a,
            recorded_by=self.curator_a,
            visit_date=self.today,
            local_visitors=50,
            domestic_visitors=30,
            foreign_visitors=20,
            total_visitors=100,
        )
        self.client.login(username="curator_ana", password="StrongPassword123!")
        resp = self.client.post(
            reverse("heritage:log_create"),
            {
                "site": self.site_a.id,
                "visit_date": self.today.isoformat(),
                "local_visitors": 60,
                "domestic_visitors": 20,
                "foreign_visitors": 20,
                "total_visitors": 100,
                "weather_condition": VisitationLog.WeatherCondition.SUNNY,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "already exists (BR-04)")
        self.assertEqual(VisitationLog.objects.count(), 1)

    def test_curator_isolation_on_visitation_logs_and_admin_override(self):
        log_a = VisitationLog.objects.create(
            site=self.site_a,
            recorded_by=self.curator_a,
            visit_date=self.today,
            local_visitors=100,
            domestic_visitors=50,
            foreign_visitors=30,
            total_visitors=180,
        )
        self.client.login(username="curator_ben", password="StrongPassword123!")
        # Curator Ben does not see Curator Ana's log in his log_list
        list_resp = self.client.get(reverse("heritage:log_list"))
        self.assertNotContains(list_resp, "Basilica Minore del Santo Niño")

        # Curator Ben cannot edit or delete Curator Ana's log
        edit_resp = self.client.post(reverse("heritage:log_update", args=[log_a.pk]))
        self.assertRedirects(edit_resp, reverse("heritage:site_detail", args=[self.site_a.slug]))
        del_resp = self.client.post(reverse("heritage:log_delete", args=[log_a.pk]))
        self.assertRedirects(del_resp, reverse("heritage:site_detail", args=[self.site_a.slug]))
        self.assertTrue(VisitationLog.objects.filter(pk=log_a.pk).exists())

        # Viewer cannot open log_list or log_create
        self.client.login(username="viewer_user", password="StrongPassword123!")
        self.assertEqual(self.client.get(reverse("heritage:log_list")).status_code, 302)
        self.assertEqual(self.client.get(reverse("heritage:log_create")).status_code, 302)

        # Admin sees all logs across curators
        self.client.login(username="admin_gov", password="StrongPassword123!")
        admin_list = self.client.get(reverse("heritage:log_list"))
        self.assertContains(admin_list, "Basilica Minore del Santo Niño")

    def test_seed_heritage_data_command_is_idempotent(self):
        call_command("seed_heritage_data")
        call_command("seed_heritage_data")
        self.assertGreaterEqual(HeritageSite.objects.count(), 6)
        self.assertGreaterEqual(VisitationLog.objects.count(), 36)


    def test_log_list_handles_malformed_and_inverted_date_filters_gracefully(self):
        self.client.login(username="curator_ana", password="StrongPassword123!")
        resp_bad = self.client.get(reverse("heritage:log_list") + "?date_from=notadate&date_to=99-99-99")
        self.assertEqual(resp_bad.status_code, 200)
        self.assertContains(resp_bad, "Invalid")

        resp_inv = self.client.get(reverse("heritage:log_list") + "?date_from=2026-12-01&date_to=2026-01-01")
        self.assertEqual(resp_inv.status_code, 200)
        self.assertContains(resp_inv, "Start date cannot be later than end date")

    def test_visitation_log_rejects_unrealistically_old_visit_date(self):
        self.client.login(username="curator_ana", password="StrongPassword123!")
        resp = self.client.post(
            reverse("heritage:log_create"),
            {
                "site": self.site_a.id,
                "visit_date": "1800-01-01",
                "local_visitors": 10,
                "domestic_visitors": 0,
                "foreign_visitors": 0,
                "total_visitors": 10,
                "weather_condition": VisitationLog.WeatherCondition.SUNNY,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "cannot be earlier than")
        self.assertEqual(VisitationLog.objects.count(), 0)

    def test_log_update_emits_capacity_warning(self):
        log = VisitationLog.objects.create(
            site=self.site_a,
            recorded_by=self.curator_a,
            visit_date=self.today,
            local_visitors=100,
            domestic_visitors=0,
            foreign_visitors=0,
            total_visitors=100,
        )
        self.client.login(username="curator_ana", password="StrongPassword123!")
        resp = self.client.post(
            reverse("heritage:log_update", args=[log.pk]),
            {
                "site": self.site_a.id,
                "visit_date": self.today.isoformat(),
                "local_visitors": 4000,
                "domestic_visitors": 0,
                "foreign_visitors": 0,
                "total_visitors": 4000,
                "weather_condition": VisitationLog.WeatherCondition.SUNNY,
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "exceeding")

    def test_curator_dashboard_shows_empty_state_when_zero_logs(self):
        self.client.login(username="curator_ana", password="StrongPassword123!")
        resp = self.client.get(reverse("accounts:curator_dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "No visitation logs recorded for your landmarks yet")
        self.assertNotContains(resp, "Sample Baseline")


    def test_avg_daily_is_atomic_integer_and_image_url_resolves(self):
        for offset, total in [(1, 100), (2, 100), (3, 102)]:
            VisitationLog.objects.create(
                site=self.site_a,
                recorded_by=self.curator_a,
                visit_date=self.today - timedelta(days=offset),
                local_visitors=total,
                domestic_visitors=0,
                foreign_visitors=0,
                total_visitors=total,
            )
        self.client.login(username="curator_ana", password="StrongPassword123!")
        resp = self.client.get(reverse("heritage:site_detail", args=[self.site_a.slug]))
        self.assertEqual(resp.status_code, 200)
        avg_val = resp.context["analytics"]["avg_daily"]
        self.assertIsInstance(avg_val, int)
        self.assertEqual(avg_val, 101)  # 302 / 3 = 100.667 -> 101 (whole person)

        self.site_a.image_url = "https://upload.wikimedia.org/wikipedia/commons/sample.jpg"
        self.site_a.save()
        self.assertIn(
            "https://upload.wikimedia.org/wikipedia/commons/sample.jpg",
            self.site_a.gallery_image_urls,
        )
        self.assertIn(self.site_a.resolved_image_url, self.site_a.gallery_image_urls)


class LandingPageTests(TestCase):
    def setUp(self):
        self.curator = User.objects.create_user(
            username="landing_curator",
            email="landing_curator@example.com",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
        )
        self.viewer = User.objects.create_user(
            username="landing_viewer",
            email="landing_viewer@example.com",
            password="StrongPassword123!",
            role=User.Role.VIEWER,
        )
        self.district = District.objects.create(
            name="Downtown Cebu",
            zone=District.Zone.METRO_CEBU,
        )
        self.category = HeritageCategory.objects.create(
            code="HIST_SHRINE",
            name="Historic Shrine",
        )
        self.published_site = HeritageSite.objects.create(
            name="Basilica Minore del Santo Nino",
            district=self.district,
            category=self.category,
            created_by=self.curator,
            municipality="Cebu City",
            established_year=1565,
            latitude=Decimal("10.29420"),
            longitude=Decimal("123.90210"),
            daily_capacity=5000,
            historical_overview="Oldest Roman Catholic church established in the Philippines in 1565.",
            is_published=True,
        )
        self.draft_site = HeritageSite.objects.create(
            name="Unpublished Draft Site",
            district=self.district,
            category=self.category,
            created_by=self.curator,
            municipality="Cebu City",
            established_year=1800,
            latitude=Decimal("10.30000"),
            longitude=Decimal("123.90000"),
            daily_capacity=300,
            historical_overview="Internal curator draft site that must remain hidden on the public landing page.",
            is_published=False,
        )
        VisitationLog.objects.create(
            site=self.published_site,
            recorded_by=self.curator,
            visit_date=timezone.localdate() - timedelta(days=2),
            local_visitors=120,
            domestic_visitors=80,
            foreign_visitors=50,
            total_visitors=250,
            weather_condition=VisitationLog.WeatherCondition.SUNNY,
        )

    def test_anonymous_landing_renders_3d_globe_charts_and_published_sites_only(self):
        resp = self.client.get(reverse("landing"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="wi-three-canvas"')
        self.assertNotContains(resp, 'id="wi-bg-canvas"')
        self.assertContains(resp, 'id="wi-visitation-chart"')
        self.assertContains(resp, 'id="wi-demographic-chart"')
        self.assertContains(resp, "landing.js")
        self.assertContains(resp, "Get Started Free")
        self.assertContains(resp, "Basilica Minore del Santo Nino")
        self.assertNotContains(resp, "Unpublished Draft Site")
        self.assertEqual(resp.context["published_site_count"], 1)
        self.assertEqual(resp.context["analytics"]["total_visitors"], 250)

    def test_authenticated_landing_shows_dashboard_cta(self):
        self.client.login(username="landing_viewer", password="StrongPassword123!")
        resp = self.client.get(reverse("landing"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Open My Dashboard")
        self.assertContains(resp, "Browse Heritage Sites")
        self.assertContains(resp, reverse("heritage:site_detail", args=[self.published_site.slug]))

    def test_landing_handles_empty_published_catalog_gracefully(self):
        HeritageSite.objects.all().delete()
        resp = self.client.get(reverse("landing"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Heritage Registry Ready")
        self.assertEqual(resp.context["published_site_count"], 0)
        self.assertEqual(resp.context["analytics"]["total_visitors"], 0)


class PD3HardeningTests(TestCase):
    """Comprehensive Project Development 3 hardening suite for reliability, security, and data integrity."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username="pd3_admin",
            email="pd3_admin@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.ADMIN,
        )
        self.curator_a = User.objects.create_user(
            username="pd3_curator_a",
            email="pd3_curator_a@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
        )
        self.curator_b = User.objects.create_user(
            username="pd3_curator_b",
            email="pd3_curator_b@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
        )
        self.viewer = User.objects.create_user(
            username="pd3_viewer",
            email="pd3_viewer@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.VIEWER,
        )
        self.district = District.objects.create(
            name="Old Downtown Cebu",
            zone=District.Zone.METRO_CEBU,
            description="Historic core of Cebu City.",
        )
        self.category = HeritageCategory.objects.create(
            code="COLONIAL_CHURCH",
            name="Spanish Colonial Church",
            description="Historic coral-stone churches.",
        )
        self.tag = PreservationTag.objects.create(
            code="NHCP_MARKER",
            name="NHCP Historical Marker",
        )
        self.site_a = HeritageSite.objects.create(
            name="Metropolitan Cathedral of Cebu",
            district=self.district,
            category=self.category,
            created_by=self.curator_a,
            municipality="Cebu City",
            established_year=1595,
            latitude=Decimal("10.29560"),
            longitude=Decimal("123.90320"),
            daily_capacity=1500,
            entry_fee=Decimal("0.00"),
            historical_overview="Ecclesiastical seat of the Archdiocese of Cebu built with coral stone walls.",
            is_published=True,
        )
        self.site_a.preservation_tags.add(self.tag)
        self.draft_a = HeritageSite.objects.create(
            name="Private Conservation Draft Vault",
            district=self.district,
            category=self.category,
            created_by=self.curator_a,
            municipality="Cebu City",
            established_year=1820,
            latitude=Decimal("10.29600"),
            longitude=Decimal("123.90350"),
            daily_capacity=120,
            entry_fee=Decimal("50.00"),
            historical_overview="Internal unpublished restoration draft site restricted to owner and admin.",
            is_published=False,
        )
        self.today = timezone.localdate()
        self.log_a = VisitationLog.objects.create(
            site=self.site_a,
            recorded_by=self.curator_a,
            visit_date=self.today - timedelta(days=1),
            local_visitors=120,
            domestic_visitors=50,
            foreign_visitors=30,
            total_visitors=200,
            weather_condition=VisitationLog.WeatherCondition.SUNNY,
        )
        self.draft_log_a = VisitationLog.objects.create(
            site=self.draft_a,
            recorded_by=self.curator_a,
            visit_date=self.today - timedelta(days=1),
            local_visitors=15,
            domestic_visitors=5,
            foreign_visitors=0,
            total_visitors=20,
            weather_condition=VisitationLog.WeatherCondition.OVERCAST,
        )

    def test_valid_site_and_visitation_log_creation_persists_atomically(self):
        self.client.login(username="pd3_curator_a", password="StrongPassword123!")
        site_resp = self.client.post(
            reverse("heritage:site_create"),
            {
                "name": "Yap-San Diego Ancestral House",
                "district": self.district.id,
                "category": self.category.id,
                "municipality": "Cebu City",
                "established_year": 1675,
                "preservation_status": HeritageSite.PreservationStatus.WELL_PRESERVED,
                "latitude": "10.29860",
                "longitude": "123.90410",
                "daily_capacity": 200,
                "entry_fee": "100.00",
                "custodian_organization": "  San Diego Family Heritage Trust  ",
                "preservation_tags": [self.tag.id],
                "image_url": "https://upload.wikimedia.org/wikipedia/commons/sample-house.jpg",
                "historical_overview": "One of the oldest residential coral-stone and hardwood ancestral houses in Cebu.",
                "is_published": "on",
            },
        )
        self.assertEqual(site_resp.status_code, 302)
        new_site = HeritageSite.objects.get(name="Yap-San Diego Ancestral House")
        self.assertEqual(new_site.custodian_organization, "San Diego Family Heritage Trust")
        self.assertIn(self.tag, new_site.preservation_tags.all())

        log_resp = self.client.post(
            reverse("heritage:site_log_create", args=[new_site.slug]),
            {
                "site": new_site.id,
                "visit_date": self.today.isoformat(),
                "local_visitors": 40,
                "domestic_visitors": 35,
                "foreign_visitors": 25,
                "total_visitors": 100,
                "weather_condition": VisitationLog.WeatherCondition.SUNNY,
                "special_event": "  Heritage Walk  ",
                "remarks": "  Smooth flow  ",
            },
        )
        self.assertRedirects(log_resp, reverse("heritage:site_detail", args=[new_site.slug]))
        saved_log = VisitationLog.objects.get(site=new_site, visit_date=self.today)
        self.assertEqual(saved_log.special_event, "Heritage Walk")
        self.assertEqual(saved_log.remarks, "Smooth flow")

    def test_invalid_inputs_rejected_server_side(self):
        self.client.login(username="pd3_curator_a", password="StrongPassword123!")
        resp = self.client.post(
            reverse("heritage:site_create"),
            {
                "name": "AB",  # too short
                "district": self.district.id,
                "category": self.category.id,
                "municipality": "X",  # too short
                "established_year": 2999,  # future year
                "preservation_status": HeritageSite.PreservationStatus.WELL_PRESERVED,
                "latitude": "8.00000",  # outside Cebu
                "longitude": "120.00000",  # outside Cebu
                "daily_capacity": 2,  # below min 10
                "entry_fee": "-10.00",  # negative
                "image_url": "ftp://malicious.example.com/file.jpg",  # disallowed scheme
                "historical_overview": "Short",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "at least 3 characters")
        self.assertContains(resp, "http:// or https://")
        self.assertFalse(HeritageSite.objects.filter(name="AB").exists())

        # Case-insensitive duplicate District and Category rejected by Admin taxonomy form
        self.client.login(username="pd3_admin", password="StrongPassword123!")
        dup_dist = self.client.post(
            reverse("heritage:taxonomy_manage"),
            {
                "form_kind": "district",
                "dist-name": "old downtown cebu",
                "dist-zone": District.Zone.METRO_CEBU,
            },
        )
        self.assertEqual(dup_dist.status_code, 200)
        self.assertContains(dup_dist, "already exists")

        dup_cat = self.client.post(
            reverse("heritage:taxonomy_manage"),
            {
                "form_kind": "category",
                "cat-code": "colonial_church",
                "cat-name": "spanish colonial church",
            },
        )
        self.assertEqual(dup_cat.status_code, 200)
        self.assertContains(dup_cat, "already exists")

        bad_kind = self.client.post(
            reverse("heritage:taxonomy_manage"),
            {"form_kind": "unknown_action"},
        )
        self.assertEqual(bad_kind.status_code, 200)
        self.assertContains(bad_kind, "Invalid taxonomy action requested")

    def test_all_core_views_require_login(self):
        protected_urls = [
            reverse("heritage:site_list"),
            reverse("heritage:site_create"),
            reverse("heritage:site_detail", args=[self.site_a.slug]),
            reverse("heritage:site_update", args=[self.site_a.slug]),
            reverse("heritage:site_delete", args=[self.site_a.slug]),
            reverse("heritage:site_log_create", args=[self.site_a.slug]),
            reverse("heritage:log_list"),
            reverse("heritage:log_create"),
            reverse("heritage:log_update", args=[self.log_a.pk]),
            reverse("heritage:log_delete", args=[self.log_a.pk]),
            reverse("heritage:taxonomy_manage"),
        ]
        login_url = reverse("accounts:login")
        for url in protected_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f"Expected redirect to login for {url}")
            self.assertIn(login_url, resp.url)

    def test_role_checks_block_viewer_and_non_admin_from_restricted_views(self):
        self.client.login(username="pd3_viewer", password="StrongPassword123!")
        for url in [
            reverse("heritage:site_create"),
            reverse("heritage:site_update", args=[self.site_a.slug]),
            reverse("heritage:site_delete", args=[self.site_a.slug]),
            reverse("heritage:log_list"),
            reverse("heritage:log_create"),
            reverse("heritage:log_update", args=[self.log_a.pk]),
            reverse("heritage:log_delete", args=[self.log_a.pk]),
            reverse("heritage:taxonomy_manage"),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f"Viewer must be blocked from {url}")
            self.assertIn(reverse("accounts:dashboard"), resp.url)

        self.client.login(username="pd3_curator_a", password="StrongPassword123!")
        tax_resp = self.client.get(reverse("heritage:taxonomy_manage"))
        self.assertRedirects(tax_resp, reverse("accounts:dashboard"), fetch_redirect_response=False)

    def test_curator_cannot_access_or_mutate_other_curators_unpublished_draft_or_logs(self):
        self.client.login(username="pd3_curator_b", password="StrongPassword123!")

        # Cannot view, edit, delete, or log against Curator A's unpublished draft
        for url in [
            reverse("heritage:site_detail", args=[self.draft_a.slug]),
            reverse("heritage:site_update", args=[self.draft_a.slug]),
            reverse("heritage:site_delete", args=[self.draft_a.slug]),
            reverse("heritage:site_log_create", args=[self.draft_a.slug]),
        ]:
            resp = self.client.get(url)
            self.assertRedirects(resp, reverse("heritage:site_list"))

        # Cannot edit or delete logs belonging to Curator A's unpublished draft (no slug leakage)
        for url in [
            reverse("heritage:log_update", args=[self.draft_log_a.pk]),
            reverse("heritage:log_delete", args=[self.draft_log_a.pk]),
        ]:
            resp = self.client.post(url)
            self.assertRedirects(resp, reverse("heritage:log_list"))
            self.assertNotIn(self.draft_a.slug, resp.url)
        self.assertTrue(VisitationLog.objects.filter(pk=self.draft_log_a.pk).exists())

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver", "127.0.0.1", "localhost"])
    def test_custom_404_page_rendered_for_invalid_urls_and_ids(self):
        self.client.login(username="pd3_curator_a", password="StrongPassword123!")
        for bad_url in [
            reverse("heritage:site_detail", args=["nonexistent-cebu-landmark-999"]),
            reverse("heritage:log_update", args=[999999]),
            reverse("heritage:log_delete", args=[999999]),
            "/heritage/does-not-exist-anywhere/",
        ]:
            resp = self.client.get(bad_url)
            self.assertEqual(resp.status_code, 404, f"Expected 404 for {bad_url}")
            self.assertContains(resp, "Landmark or Page Not Found", status_code=404)
            self.assertNotContains(resp, "Traceback", status_code=404)

    def test_custom_500_and_403_handlers_render_without_traceback(self):
        rf = RequestFactory()
        req = rf.get("/simulated-error/")
        req.user = self.curator_a

        resp_500 = custom_500(req)
        self.assertEqual(resp_500.status_code, 500)
        self.assertIn(b"HTTP 500", resp_500.content)
        self.assertNotIn(b"Traceback", resp_500.content)

        resp_403 = custom_403(req)
        self.assertEqual(resp_403.status_code, 403)
        self.assertIn(b"HTTP 403", resp_403.content)

    def test_delete_actions_require_post_and_confirmation_page(self):
        self.client.login(username="pd3_curator_a", password="StrongPassword123!")

        get_site_del = self.client.get(reverse("heritage:site_delete", args=[self.site_a.slug]))
        self.assertEqual(get_site_del.status_code, 200)
        self.assertTemplateUsed(get_site_del, "heritage/site_confirm_delete.html")
        self.assertTrue(HeritageSite.objects.filter(pk=self.site_a.pk).exists())

        get_log_del = self.client.get(reverse("heritage:log_delete", args=[self.log_a.pk]))
        self.assertEqual(get_log_del.status_code, 200)
        self.assertTemplateUsed(get_log_del, "heritage/log_confirm_delete.html")
        self.assertTrue(VisitationLog.objects.filter(pk=self.log_a.pk).exists())

        # Logout must also reject GET requests
        get_logout = self.client.get(reverse("accounts:logout"))
        self.assertEqual(get_logout.status_code, 405)

    def test_csrf_protection_blocks_forged_post_requests(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.curator_a)
        for url in [
            reverse("heritage:site_create"),
            reverse("heritage:site_delete", args=[self.site_a.slug]),
            reverse("heritage:log_create"),
            reverse("heritage:log_delete", args=[self.log_a.pk]),
        ]:
            resp = csrf_client.post(url, {})
            self.assertEqual(resp.status_code, 403, f"CSRF check must reject forged POST to {url}")
        self.assertTrue(HeritageSite.objects.filter(pk=self.site_a.pk).exists())
        self.assertTrue(VisitationLog.objects.filter(pk=self.log_a.pk).exists())

    def test_database_constraints_and_on_delete_protect_enforced(self):
        with self.assertRaises(ProtectedError):
            self.district.delete()
        with self.assertRaises(ProtectedError):
            self.category.delete()

        # DB-level CheckConstraint for BR-01 (sum mismatch)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                VisitationLog.objects.create(
                    site=self.site_a,
                    recorded_by=self.curator_a,
                    visit_date=self.today,
                    local_visitors=10,
                    domestic_visitors=10,
                    foreign_visitors=10,
                    total_visitors=99,
                )

        # DB-level UniqueConstraint for BR-04 (duplicate site + visit_date)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                VisitationLog.objects.create(
                    site=self.site_a,
                    recorded_by=self.curator_a,
                    visit_date=self.log_a.visit_date,
                    local_visitors=10,
                    domestic_visitors=0,
                    foreign_visitors=0,
                    total_visitors=10,
                )

    def test_list_pages_use_select_and_prefetch_without_n_plus_one(self):
        self.client.login(username="pd3_curator_a", password="StrongPassword123!")

        with CaptureQueriesContext(connection) as baseline_sites_ctx:
            resp_base_sites = self.client.get(reverse("heritage:site_list"))
        self.assertEqual(resp_base_sites.status_code, 200)

        with CaptureQueriesContext(connection) as baseline_logs_ctx:
            resp_base_logs = self.client.get(reverse("heritage:log_list"))
        self.assertEqual(resp_base_logs.status_code, 200)

        for idx in range(5):
            site = HeritageSite.objects.create(
                name=f"Heritage Landmark {idx}",
                district=self.district,
                category=self.category,
                created_by=self.curator_a,
                municipality="Cebu City",
                established_year=1700 + idx,
                latitude=Decimal("10.29500"),
                longitude=Decimal("123.90300"),
                daily_capacity=500,
                historical_overview="Historical landmark record used to verify bounded SQL query counts.",
                is_published=True,
            )
            site.preservation_tags.add(self.tag)
            VisitationLog.objects.create(
                site=site,
                recorded_by=self.curator_a,
                visit_date=self.today - timedelta(days=idx + 2),
                local_visitors=50,
                domestic_visitors=25,
                foreign_visitors=25,
                total_visitors=100,
            )

        with CaptureQueriesContext(connection) as scaled_sites_ctx:
            resp_sites = self.client.get(reverse("heritage:site_list"))
        self.assertEqual(resp_sites.status_code, 200)
        self.assertEqual(len(scaled_sites_ctx), len(baseline_sites_ctx))

        with CaptureQueriesContext(connection) as scaled_logs_ctx:
            resp_logs = self.client.get(reverse("heritage:log_list"))
        self.assertEqual(resp_logs.status_code, 200)
        self.assertLessEqual(len(scaled_logs_ctx), len(baseline_logs_ctx))

    def test_site_create_rolls_back_atomically_on_m2m_failure(self):
        self.client.login(username="pd3_curator_a", password="StrongPassword123!")
        with patch.object(HeritageSiteForm, "_save_m2m", side_effect=RuntimeError("Simulated M2M failure")):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("heritage:site_create"),
                    {
                        "name": "Atomic Rollback Landmark",
                        "district": self.district.id,
                        "category": self.category.id,
                        "municipality": "Cebu City",
                        "established_year": 1750,
                        "preservation_status": HeritageSite.PreservationStatus.WELL_PRESERVED,
                        "latitude": "10.29500",
                        "longitude": "123.90300",
                        "daily_capacity": 300,
                        "entry_fee": "0.00",
                        "preservation_tags": [self.tag.id],
                        "historical_overview": "Landmark created during simulated M2M failure to verify atomic rollback.",
                        "is_published": "on",
                    },
                )
        self.assertFalse(HeritageSite.objects.filter(name="Atomic Rollback Landmark").exists())


class PD4AuditFixesTests(TestCase):
    """Regression suite verifying all PD3 live-audit findings (ISS-01 to ISS-12) resolved for PD4."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username="pd4_admin",
            email="pd4_admin@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.ADMIN,
        )
        self.curator_a = User.objects.create_user(
            username="pd4_curator_a",
            email="pd4_curator_a@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
        )
        self.curator_b = User.objects.create_user(
            username="pd4_curator_b",
            email="pd4_curator_b@wanderinsight.ph",
            password="StrongPassword123!",
            role=User.Role.CURATOR,
        )
        self.district = District.objects.create(
            name="Cebu Heritage Core",
            zone=District.Zone.METRO_CEBU,
        )
        self.category = HeritageCategory.objects.create(
            code="PD4_CHURCH",
            name="Colonial Church",
        )
        self.site = HeritageSite.objects.create(
            name="San Nicolas Church",
            district=self.district,
            category=self.category,
            created_by=self.curator_a,
            municipality="Cebu City",
            established_year=1584,
            latitude=Decimal("10.29120"),
            longitude=Decimal("123.89010"),
            daily_capacity=800,
            historical_overview="Historic Augustinian parish established in 1584 in San Nicolas, Cebu City.",
            is_published=True,
        )

    def test_iss01_demoting_admin_revokes_is_staff(self):
        self.assertTrue(self.admin.is_staff)
        self.admin.role = User.Role.CURATOR
        self.admin.save()
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_staff)

    def test_iss02_visitor_count_upper_bound_rejects_overflow(self):
        self.client.login(username="pd4_curator_a", password="StrongPassword123!")
        resp = self.client.post(
            reverse("heritage:log_create"),
            {
                "site": self.site.id,
                "visit_date": timezone.localdate().isoformat(),
                "local_visitors": 1500000000,
                "domestic_visitors": 1500000000,
                "foreign_visitors": 0,
                "total_visitors": 3000000000,
                "weather_condition": VisitationLog.WeatherCondition.SUNNY,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(VisitationLog.objects.filter(site=self.site).exists())

    def test_iss03_case_insensitive_username_rejected_on_registration(self):
        form = RegistrationForm(
            data={
                "username": "PD4_Curator_A",
                "first_name": "Duplicate",
                "last_name": "Case",
                "email": "unique_case@wanderinsight.ph",
                "role": User.Role.VIEWER,
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("username", form.errors)

    def test_iss04_spoofed_bmp_image_rejected_by_pillow_format_check(self):
        buf = io.BytesIO()
        Image.new("RGB", (16, 16), color="red").save(buf, format="BMP")
        spoofed = SimpleUploadedFile("fake.jpg", buf.getvalue(), content_type="image/jpeg")

        profile_form = ProfileForm(
            data={
                "first_name": "Maria",
                "last_name": "Santos",
                "email": self.curator_a.email,
                "contact_number": "+63 917 555 1234",
            },
            files={"profile_photo": spoofed},
            instance=self.curator_a,
        )
        self.assertFalse(profile_form.is_valid())
        self.assertIn("profile_photo", profile_form.errors)

    def test_iss05_reassigned_site_revokes_former_curator_log_access(self):
        log = VisitationLog.objects.create(
            site=self.site,
            recorded_by=self.curator_a,
            visit_date=timezone.localdate() - timedelta(days=1),
            local_visitors=40,
            domestic_visitors=30,
            foreign_visitors=10,
            total_visitors=80,
        )
        self.assertTrue(log.can_manage(self.curator_a))
        self.site.created_by = self.curator_b
        self.site.save()
        log.refresh_from_db()
        self.assertFalse(log.can_manage(self.curator_a))
        self.assertTrue(log.can_manage(self.curator_b))

    def test_iss07_iss08_iss09_malformed_query_params_do_not_500(self):
        self.client.login(username="pd4_curator_a", password="StrongPassword123!")

        # ISS-07: Impossible calendar date (2025-02-30)
        resp_date = self.client.get(
            reverse("heritage:log_list") + "?date_from=not-a-date&date_to=2025-02-30"
        )
        self.assertEqual(resp_date.status_code, 200)

        # ISS-08: Unicode superscript digit '²' (%C2%B2)
        resp_super_site = self.client.get(reverse("heritage:site_list") + "?district=%C2%B2&category=%C2%B2")
        self.assertEqual(resp_super_site.status_code, 200)
        resp_super_log = self.client.get(reverse("heritage:log_list") + "?site=%C2%B2")
        self.assertEqual(resp_super_log.status_code, 200)

        # ISS-09: NUL byte (%00) in search query
        resp_nul = self.client.get(reverse("heritage:site_list") + "?q=%00test")
        self.assertEqual(resp_nul.status_code, 200)

    def test_iss11_contact_number_requires_at_least_seven_digits(self):
        form = ProfileForm(
            data={
                "first_name": "Maria",
                "last_name": "Santos",
                "email": self.curator_a.email,
                "contact_number": "-------",
            },
            instance=self.curator_a,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("contact_number", form.errors)

    def test_iss12_reserved_slug_branded_csrf_and_styled_405_logout(self):
        # Reserved slug 'new' does not collide with /heritage/sites/new/
        site_new = HeritageSite.objects.create(
            name="New",
            district=self.district,
            category=self.category,
            created_by=self.curator_a,
            municipality="Cebu City",
            established_year=1900,
            latitude=Decimal("10.29500"),
            longitude=Decimal("123.90300"),
            daily_capacity=200,
            historical_overview="Historic building whose name collides with the reserved create path.",
        )
        self.assertNotEqual(site_new.slug, "new")
        self.assertTrue(site_new.slug.startswith("new-site"))

        # Branded CSRF failure view returns 403 with WanderInsight copy
        rf = RequestFactory()
        req = rf.post("/accounts/login/")
        req.user = self.curator_a
        csrf_resp = custom_csrf_failure(req, reason="CSRF token missing.")
        self.assertEqual(csrf_resp.status_code, 403)
        self.assertIn(b"Form Session Expired", csrf_resp.content)

        # GET /accounts/logout/ returns styled 405 with Allow: POST (not 0-byte empty body)
        self.client.login(username="pd4_curator_a", password="StrongPassword123!")
        resp_get = self.client.get(reverse("accounts:logout"))
        self.assertEqual(resp_get.status_code, 405)
        self.assertEqual(resp_get["Allow"], "POST")
        self.assertContains(resp_get, "Use the Log Out Button", status_code=405)



