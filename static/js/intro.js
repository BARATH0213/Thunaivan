(function () {
    "use strict";

    var root = document.documentElement;
    var overlay = document.getElementById("thIntroOverlay");
    var canvas = document.getElementById("thIntroCanvas");

    function finishNow() {
        root.classList.remove("th-intro-active");
        if (overlay && overlay.parentNode) {
            overlay.parentNode.removeChild(overlay);
        }
    }

    if (!root.classList.contains("th-intro-active")) {
        return;
    }

    if (!overlay || !canvas || !canvas.getContext) {
        finishNow();
        return;
    }

    var urls = {
        globe: overlay.getAttribute("data-globe-src"),
        left: overlay.getAttribute("data-left-src"),
        right: overlay.getAttribute("data-right-src"),
        full: overlay.getAttribute("data-full-src")
    };

    if (!urls.globe || !urls.left || !urls.right || !urls.full) {
        finishNow();
        return;
    }

    // Hard failsafe so a broken network asset never traps the visitor
    var failsafeTimer = window.setTimeout(function () {
        fadeOutAndRemove();
    }, 6500);

    var blockKeys = function (e) {
        if (root.classList.contains("th-intro-active")) {
            e.preventDefault();
            e.stopPropagation();
        }
    };
    window.addEventListener("keydown", blockKeys, { capture: true });

    var finished = false;
    function fadeOutAndRemove() {
        if (finished) return;
        finished = true;
        window.clearTimeout(failsafeTimer);
        window.removeEventListener("keydown", blockKeys, { capture: true });
        overlay.classList.add("is-fading");
        root.classList.remove("th-intro-active");
        window.setTimeout(function () {
            if (overlay && overlay.parentNode) {
                overlay.parentNode.removeChild(overlay);
            }
        }, 560);
    }

    function loadImg(src) {
        return new Promise(function (resolve, reject) {
            var img = new Image();
            img.onload = function () { resolve(img); };
            img.onerror = reject;
            img.src = src;
        });
    }

    function clamp01(t) {
        return Math.max(0, Math.min(1, t));
    }

    function easeOutCubic(t) {
        return 1 - Math.pow(1 - t, 3);
    }

    function easeInOutCubic(t) {
        return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    }

    Promise.all([
        loadImg(urls.globe),
        loadImg(urls.left),
        loadImg(urls.right),
        loadImg(urls.full)
    ]).then(function (loaded) {
        var imgs = {
            globe: loaded[0],
            left: loaded[1],
            right: loaded[2],
            full: loaded[3]
        };

        var ctx = canvas.getContext("2d");
        var W = 0;
        var H = 0;
        var dpr = 1;

        function resizeCanvas() {
            dpr = Math.min(window.devicePixelRatio || 1, 2);
            W = window.innerWidth;
            H = window.innerHeight;
            canvas.width = Math.round(W * dpr);
            canvas.height = Math.round(H * dpr);
            canvas.style.width = W + "px";
            canvas.style.height = H + "px";
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }

        resizeCanvas();
        window.addEventListener("resize", resizeCanvas);

        var startTs = null;
        var TOTAL_DURATION = 3.75; // seconds before overlay fades out to reveal website

        function render(ts) {
            if (finished) return;
            if (startTs === null) startTs = ts;
            var t = (ts - startTs) / 1000;

            // Background radial stage
            var maxDim = Math.max(W, H);
            var bgGrad = ctx.createRadialGradient(W / 2, H / 2, 30, W / 2, H / 2, maxDim * 0.72);
            bgGrad.addColorStop(0, "#FFFFFF");
            bgGrad.addColorStop(0.6, "#F4F1FF");
            bgGrad.addColorStop(1, "#E6DFFF");
            ctx.fillStyle = bgGrad;
            ctx.fillRect(0, 0, W, H);

            // Responsive base dimensions matching 480x234 logo aspect ratio
            var baseW = Math.min(W * 0.80, H * 0.82, 620);
            var baseH = baseW * (234 / 480);
            var centerX = W / 2;
            var centerY = H / 2 - Math.min(34, H * 0.05);

            // Soft purple/gold radial aura
            ctx.save();
            ctx.globalAlpha = 0.28 * (1 - clamp01((t - 3.25) / 0.5));
            var aura = ctx.createRadialGradient(centerX, centerY, 15, centerX, centerY, baseW * 0.65);
            aura.addColorStop(0, "rgba(76, 50, 168, 0.22)");
            aura.addColorStop(0.55, "rgba(251, 191, 36, 0.14)");
            aura.addColorStop(1, "rgba(255, 255, 255, 0)");
            ctx.fillStyle = aura;
            ctx.fillRect(0, 0, W, H);
            ctx.restore();

            // Stage 1 (0.0s -> 1.25s): World structured globe fills the screen, then settles to center
            var globeRadiusAtBase = baseW * 0.215;
            var fillScale = Math.max(W, H) / (globeRadiusAtBase * 1.45);
            fillScale = Math.max(2.6, Math.min(fillScale, 5.2));

            var globeScale = 1.0;
            var globeAlpha = 1.0;
            if (t < 0.70) {
                var pFill = easeOutCubic(t / 0.70);
                globeScale = 0.15 + (fillScale - 0.15) * pFill;
                globeAlpha = clamp01(t / 0.20);
            } else if (t < 1.25) {
                var pSettle = easeInOutCubic((t - 0.70) / 0.55);
                globeScale = fillScale + (1.0 - fillScale) * pSettle;
            }

            // Stage 2 (1.10s -> 2.85s): Two hands emerge from behind globe -> sweep side-to-side -> wrap forward into front original position
            var hp = clamp01((t - 1.10) / 1.75);
            var behindStage = hp < 0.46;
            var leftX = 0, leftY = 0, rightX = 0, rightY = 0;
            var handScale = 1.0, leftRot = 0, rightRot = 0, handAlpha = 0;
            var unitX = baseW / 624;
            var unitY = baseH / 304;

            if (hp > 0) {
                handAlpha = clamp01(hp / 0.14);
                if (behindStage) {
                    var p1 = easeOutCubic(hp / 0.46);
                    leftX = (110 * (1 - p1) - 240 * p1) * unitX;
                    leftY = (18 * (1 - p1) - 28 * p1) * unitY;
                    rightX = (-110 * (1 - p1) + 240 * p1) * unitX;
                    rightY = (-18 * (1 - p1) + 28 * p1) * unitY;
                    handScale = 0.52 + 0.42 * p1;
                    leftRot = 0.24 * (1 - p1) - 0.14 * p1;
                    rightRot = 0.24 * (1 - p1) - 0.14 * p1;
                } else {
                    var p2 = easeInOutCubic((hp - 0.46) / 0.54);
                    leftX = -240 * (1 - p2) * unitX;
                    leftY = -28 * (1 - p2) * unitY;
                    rightX = 240 * (1 - p2) * unitX;
                    rightY = 28 * (1 - p2) * unitY;
                    handScale = 0.94 + 0.12 * Math.sin(p2 * Math.PI) + 0.06 * p2;
                    leftRot = -0.14 * (1 - p2);
                    rightRot = -0.14 * (1 - p2);
                }
            }

            function drawLayer(img, dx, dy, sc, rot, alpha) {
                if (alpha <= 0.01) return;
                ctx.save();
                ctx.globalAlpha = alpha;
                ctx.translate(centerX + dx, centerY + dy);
                ctx.rotate(rot);
                ctx.scale(sc, sc);
                ctx.drawImage(img, -baseW / 2, -baseH / 2, baseW, baseH);
                ctx.restore();
            }

            // Stage 3 (2.80s -> 3.15s): Exact official THUNAIVAN logo arrives
            var exactMix = clamp01((t - 2.80) / 0.30);

            if (exactMix < 1.0) {
                if (behindStage && hp > 0) {
                    drawLayer(imgs.left, leftX, leftY, handScale, leftRot, handAlpha * (1 - exactMix) * 0.9);
                    drawLayer(imgs.right, rightX, rightY, handScale, rightRot, handAlpha * (1 - exactMix) * 0.9);
                }
                drawLayer(imgs.globe, 0, 0, globeScale, 0, globeAlpha * (1 - exactMix));
                if (!behindStage && hp > 0) {
                    drawLayer(imgs.left, leftX, leftY, handScale, leftRot, handAlpha * (1 - exactMix));
                    drawLayer(imgs.right, rightX, rightY, handScale, rightRot, handAlpha * (1 - exactMix));
                }
            }

            if (exactMix > 0) {
                var pulse = t < 3.25 ? (1 + 0.04 * Math.sin(((t - 2.80) / 0.45) * Math.PI)) : 1.0;
                drawLayer(imgs.full, 0, 0, pulse, 0, exactMix);
            }

            // Wordmark & Tamil tagline reveal cleanly below the logo
            if (t >= 2.88) {
                var wp = easeOutCubic(clamp01((t - 2.88) / 0.42));
                var titleSize = Math.round(Math.max(24, Math.min(44, baseW * 0.072)));
                var subSize = Math.round(Math.max(12, Math.min(22, baseW * 0.036)));
                var textY = centerY + baseH / 2 + Math.max(42, titleSize * 1.15);

                ctx.save();
                ctx.globalAlpha = wp;
                ctx.textAlign = "center";
                ctx.fillStyle = "#271B66";
                ctx.font = "800 " + titleSize + 'px "Plus Jakarta Sans", "Inter", "Segoe UI", sans-serif';
                ctx.fillText("THUNAIVAN", centerX, textY + (1 - wp) * 12);

                ctx.fillStyle = "#D97706";
                ctx.font = "700 " + subSize + 'px "Noto Sans Tamil", "Inter", sans-serif';
                ctx.fillText("துணைவன் • Helping Each Other Across the World", centerX, textY + Math.round(titleSize * 0.85) + (1 - wp) * 12);
                ctx.restore();
            }

            if (t >= TOTAL_DURATION) {
                window.removeEventListener("resize", resizeCanvas);
                fadeOutAndRemove();
                return;
            }

            window.requestAnimationFrame(render);
        }

        window.requestAnimationFrame(render);
    }).catch(function () {
        fadeOutAndRemove();
    });
})();
