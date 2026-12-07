/**
 * WanderInsight — Standalone 3D Earth Globe & Interactive Card Tilt
 * 1) #wi-three-canvas: Standalone free-floating 3D Earth Globe with procedural GLSL shader,
 *    drifting cloud layer, atmosphere rim, pulsing Cebu landmark beacons, and 360° drag rotation.
 * 2) Interactive perspective glare & tilt on KPI and featured cards.
 */
(function () {
  const motionMq = window.matchMedia("(prefers-reduced-motion: reduce)");
  let reduceMotion = motionMq.matches;
  motionMq.addEventListener("change", function (e) {
    reduceMotion = e.matches;
  });

  /* ==========================================================================
   * 1. STANDALONE REALISTIC 3D EARTH GLOBE (#wi-three-canvas)
   *    Free-floating realistic 3D planet with deep ocean, green continents,
   *    elevated highland relief, specular water reflections, soft drifting
   *    cloud layer, sky-blue atmosphere rim, Cebu heritage landmark pins,
   *    and click-and-drag 360° interactive rotation.
   * ========================================================================== */
  function initHeroGlobe() {
    const container = document.getElementById("wi-three-canvas");
    if (!container || typeof THREE === "undefined") return;

    const width = container.clientWidth || 460;
    const height = container.clientHeight || 420;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 100);
    camera.position.set(0, 0.12, 4.75);

    const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.domElement.setAttribute("role", "img");
    renderer.domElement.setAttribute("aria-label", "Interactive 3D Earth globe with Cebu cultural heritage beacons. Drag to rotate.");
    container.replaceChildren(renderer.domElement);

    const root = new THREE.Group();
    scene.add(root);

    // 1. Realistic GLSL Procedural Earth Shader (Blue Oceans, Specular Sun Glint,
    //    Coastal Shallows, Lush Green Forests/Plains, Highland Mountains & Cloud Layer)
    const earthUniforms = {
      uTime: { value: 0 },
      uLightDir: { value: new THREE.Vector3(0.75, 0.55, 0.9).normalize() },
    };

    const earthVert = [
      "varying vec3 vNormal;",
      "varying vec3 vViewPos;",
      "varying vec3 vLocalPos;",
      "void main() {",
      "  vLocalPos = normalize(position);",
      "  vNormal = normalize(normalMatrix * normal);",
      "  vec4 mvPos = modelViewMatrix * vec4(position, 1.0);",
      "  vViewPos = -mvPos.xyz;",
      "  gl_Position = projectionMatrix * mvPos;",
      "}"
    ].join("\n");

    const earthFrag = [
      "uniform float uTime;",
      "uniform vec3 uLightDir;",
      "varying vec3 vNormal;",
      "varying vec3 vViewPos;",
      "varying vec3 vLocalPos;",
      "",
      "// 3D Simplex-like FBM noise for realistic continental coastlines & islands",
      "float hash(vec3 p) {",
      "  p = fract(p * 0.3183099 + 0.1);",
      "  p *= 17.0;",
      "  return fract(p.x * p.y * p.z * (p.x + p.y + p.z));",
      "}",
      "float noise(vec3 x) {",
      "  vec3 i = floor(x);",
      "  vec3 f = fract(x);",
      "  f = f * f * (3.0 - 2.0 * f);",
      "  return mix(",
      "    mix(mix(hash(i + vec3(0,0,0)), hash(i + vec3(1,0,0)), f.x),",
      "        mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),",
      "    mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x),",
      "        mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z);",
      "}",
      "float fbm(vec3 p) {",
      "  float v = 0.0;",
      "  float a = 0.52;",
      "  for (int i = 0; i < 5; i++) {",
      "    v += a * noise(p);",
      "    p = p * 2.07 + vec3(1.7, 9.2, 3.4);",
      "    a *= 0.5;",
      "  }",
      "  return v;",
      "}",
      "",
      "void main() {",
      "  vec3 N = normalize(vNormal);",
      "  vec3 V = normalize(vViewPos);",
      "  vec3 L = normalize(uLightDir);",
      "",
      "  // Continental elevation field",
      "  vec3 p = vLocalPos * 2.45 + vec3(0.4, 1.1, 2.2);",
      "  float h = fbm(p);",
      "  float detail = fbm(vLocalPos * 9.5);",
      "  float seaLevel = 0.495;",
      "",
      "  // Realistic Ocean Palette (deep ocean -> turquoise coastal shelf)",
      "  vec3 deepOcean = vec3(0.05, 0.23, 0.46);",
      "  vec3 midOcean  = vec3(0.08, 0.36, 0.62);",
      "  vec3 shallow   = vec3(0.14, 0.58, 0.71);",
      "  float waterDepth = clamp((seaLevel - h) / 0.22, 0.0, 1.0);",
      "  vec3 oceanCol = mix(shallow, mix(midOcean, deepOcean, waterDepth), smoothstep(0.0, 0.65, waterDepth));",
      "",
      "  // Realistic Land Palette (sandy beach -> lush emerald lowland -> deep forest -> mountain -> polar/peak)",
      "  vec3 sandCol     = vec3(0.84, 0.78, 0.58);",
      "  vec3 lushGreen   = vec3(0.20, 0.54, 0.24);",
      "  vec3 deepForest  = vec3(0.11, 0.38, 0.17);",
      "  vec3 highland    = vec3(0.46, 0.42, 0.29);",
      "  vec3 mountainTop = vec3(0.88, 0.89, 0.90);",
      "",
      "  float landElev = clamp((h - seaLevel) / 0.28, 0.0, 1.0);",
      "  vec3 landCol = mix(sandCol, lushGreen, smoothstep(0.0, 0.10, landElev));",
      "  landCol = mix(landCol, deepForest, smoothstep(0.12, 0.48, landElev + detail * 0.15));",
      "  landCol = mix(landCol, highland, smoothstep(0.52, 0.80, landElev));",
      "  landCol = mix(landCol, mountainTop, smoothstep(0.80, 0.98, landElev));",
      "",
      "  // Polar latitude snow caps",
      "  float lat = abs(vLocalPos.y);",
      "  landCol = mix(landCol, vec3(0.95, 0.97, 0.99), smoothstep(0.76, 0.88, lat + detail * 0.08));",
      "",
      "  // Smooth anti-aliased coastline transition",
      "  float isLand = smoothstep(seaLevel - 0.008, seaLevel + 0.008, h);",
      "  vec3 surfaceCol = mix(oceanCol, landCol, isLand);",
      "",
      "  // Soft drifting atmospheric clouds",
      "  vec3 cloudPos = vLocalPos * 3.4 + vec3(uTime * 0.015, 0.0, -uTime * 0.01);",
      "  float clouds = smoothstep(0.55, 0.78, fbm(cloudPos));",
      "  surfaceCol = mix(surfaceCol, vec3(0.98, 0.99, 1.0), clouds * 0.55);",
      "",
      "  // Directional sunlight + ambient sky hemisphere + ocean specular sun reflection",
      "  float diff = max(dot(N, L), 0.0);",
      "  float ambient = 0.34;",
      "  vec3 H = normalize(L + V);",
      "  float spec = pow(max(dot(N, H), 0.0), 36.0) * (1.0 - isLand) * (1.0 - clouds * 0.8) * 0.55;",
      "",
      "  // Soft natural blue atmosphere rim",
      "  float fresnel = pow(1.0 - max(dot(N, V), 0.0), 2.8);",
      "  vec3 atmoCol = vec3(0.38, 0.72, 0.96);",
      "",
      "  vec3 finalCol = surfaceCol * (ambient + diff * 0.82) + vec3(1.0, 0.97, 0.90) * spec;",
      "  finalCol = mix(finalCol, atmoCol, fresnel * 0.38);",
      "  gl_FragColor = vec4(finalCol, 1.0);",
      "}"
    ].join("\n");

    const earthGeo = new THREE.SphereGeometry(1.42, 64, 48);
    const earthMat = new THREE.ShaderMaterial({
      uniforms: earthUniforms,
      vertexShader: earthVert,
      fragmentShader: earthFrag,
    });
    const earthMesh = new THREE.Mesh(earthGeo, earthMat);
    root.add(earthMesh);

    // 2. Soft Sky-Blue Outer Atmosphere Halo
    const atmoGeo = new THREE.SphereGeometry(1.51, 48, 36);
    const atmoMat = new THREE.ShaderMaterial({
      vertexShader: earthVert,
      fragmentShader: [
        "varying vec3 vNormal;",
        "varying vec3 vViewPos;",
        "void main() {",
        "  float rim = pow(1.0 - abs(dot(normalize(vNormal), normalize(vViewPos))), 3.2);",
        "  gl_FragColor = vec4(0.35, 0.70, 0.95, rim * 0.32);",
        "}"
      ].join("\n"),
      transparent: true,
      depthWrite: false,
      side: THREE.BackSide,
    });
    root.add(new THREE.Mesh(atmoGeo, atmoMat));

    // 3. Subtle Brass Heritage Equator Ring & Cebu Landmark Pins
    const ringMatGold = new THREE.MeshBasicMaterial({
      color: 0xc8922e,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.32,
    });
    const ring1 = new THREE.Mesh(new THREE.RingGeometry(1.66, 1.678, 72), ringMatGold);
    ring1.rotation.x = Math.PI / 2.25;
    ring1.rotation.y = 0.25;
    root.add(ring1);

    const beaconPositions = [
      [0.85, 0.62, 0.88],   // Basilica Minore del Sto. Nino
      [0.72, 0.48, 1.05],   // Magellan's Cross
      [0.95, 0.35, 0.90],   // Fort San Pedro
      [-0.65, 0.78, 0.91],  // Yap-Sandiego Ancestral House
      [0.42, -0.55, 1.18],  // Museo Sugbo
      [-0.82, -0.42, 0.98], // Casa Gorordo Museum
      [0.15, 0.98, 0.92],   // Taoist Temple
      [-0.38, 0.52, 1.19],  // Heritage of Cebu Monument
    ];

    const beaconGroup = new THREE.Group();
    root.add(beaconGroup);

    const dotGeo = new THREE.SphereGeometry(0.036, 12, 12);
    const dotMat = new THREE.MeshBasicMaterial({ color: 0xf59e0b });
    const haloGeo = new THREE.RingGeometry(0.048, 0.068, 24);
    const haloMat = new THREE.MeshBasicMaterial({
      color: 0xffffff,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.8,
    });

    const pulseHalos = [];
    beaconPositions.forEach(function (pos, idx) {
      const surfaceVec = new THREE.Vector3(pos[0], pos[1], pos[2]).normalize().multiplyScalar(1.435);
      const dot = new THREE.Mesh(dotGeo, dotMat);
      dot.position.copy(surfaceVec);
      beaconGroup.add(dot);

      const halo = new THREE.Mesh(haloGeo, haloMat.clone());
      halo.position.copy(surfaceVec.clone().multiplyScalar(1.005));
      halo.lookAt(surfaceVec.clone().multiplyScalar(2));
      halo.userData = { phase: idx * 0.8 };
      beaconGroup.add(halo);
      pulseHalos.push(halo);
    });

    // Interactive Click-and-Drag 360° Spin + Pointer Parallax
    let isDragging = false;
    let prevX = 0;
    let prevY = 0;
    let dragRotY = 0;
    let dragRotX = 0;
    let targetRotX = 0.14;
    let targetRotY = 0;

    container.addEventListener("pointerdown", function (e) {
      isDragging = true;
      prevX = e.clientX;
      prevY = e.clientY;
    });
    window.addEventListener("pointerup", function () {
      isDragging = false;
    });
    window.addEventListener("pointermove", function (e) {
      if (isDragging) {
        dragRotY += (e.clientX - prevX) * 0.008;
        dragRotX += (e.clientY - prevY) * 0.006;
        prevX = e.clientX;
        prevY = e.clientY;
      }
      targetRotY = (e.clientX / window.innerWidth - 0.5) * 0.55 + dragRotY;
      targetRotX = 0.14 + (e.clientY / window.innerHeight - 0.5) * 0.35 + dragRotX;
    });

    renderer.render(scene, camera);
    if (reduceMotion) return;

    let t = 0;
    function animate() {
      requestAnimationFrame(animate);
      t += 0.02;
      earthUniforms.uTime.value = t;

      // Gentle floating bob
      root.position.y = Math.sin(t * 0.8) * 0.05;

      // Rotate Earth & landmarks together
      earthMesh.rotation.y += 0.0025;
      beaconGroup.rotation.y += 0.0025;
      ring1.rotation.z += 0.0018;

      for (let i = 0; i < pulseHalos.length; i++) {
        const h = pulseHalos[i];
        const s = 1 + 0.45 * (0.5 + 0.5 * Math.sin(t * 2.2 + h.userData.phase));
        h.scale.set(s, s, 1);
        h.material.opacity = 1.05 - s * 0.5;
      }

      root.rotation.y += (targetRotY - root.rotation.y) * 0.06;
      root.rotation.x += (targetRotX - root.rotation.x) * 0.06;
      renderer.render(scene, camera);
    }
    animate();

    window.addEventListener("resize", function () {
      const w = container.clientWidth || 460;
      const h = container.clientHeight || 420;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
  }

  /* ==========================================================================
   * 2. 3D PERSPECTIVE CARD GLARE & TILT ON INTERACTIVE CARDS
   * ========================================================================== */
  function initInteractiveCards() {
    if (reduceMotion) return;
    const cards = document.querySelectorAll(".kpi-card, .card-interactive");
    cards.forEach(function (card) {
      card.addEventListener("pointermove", function (e) {
        const rect = card.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const rx = -((y / rect.height) - 0.5) * 6;
        const ry = ((x / rect.width) - 0.5) * 6;
        card.style.transform =
          "perspective(700px) rotateX(" + rx.toFixed(2) + "deg) rotateY(" + ry.toFixed(2) + "deg) translateY(-3px)";
        card.style.setProperty("--card-spot-x", x + "px");
        card.style.setProperty("--card-spot-y", y + "px");
      });
      card.addEventListener("pointerleave", function () {
        card.style.transform = "";
      });
    });
  }

  function boot() {
    initHeroGlobe();
    initInteractiveCards();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
