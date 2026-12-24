(function () {
    function attachStreetTiles(map) {
        const primaryLayer = L.tileLayer(
            'https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png',
            {
                subdomains: 'abcd',
                maxZoom: 20,
                attribution: '&copy; OpenStreetMap contributors &copy; CARTO'
            }
        );

        let fallbackAttached = false;
        let tileErrors = 0;
        primaryLayer.on('tileerror', function () {
            tileErrors += 1;
            if (!fallbackAttached && tileErrors >= 3) {
                fallbackAttached = true;
                L.tileLayer(
                    'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
                    {
                        maxZoom: 19,
                        attribution: 'Tiles &copy; Esri'
                    }
                ).addTo(map);
            }
        });

        primaryLayer.addTo(map);
    }

    function updateGoogleMapsEmbed(config, lat, lng, zoom) {
        const fixedLat = parseFloat(lat).toFixed(6);
        const fixedLng = parseFloat(lng).toFixed(6);
        const z = zoom || 16;

        if (config.googleFrameId) {
            const frame = document.getElementById(config.googleFrameId);
            if (frame) {
                const targetSrc =
                    'https://maps.google.com/maps?q=' +
                    fixedLat + ',' + fixedLng +
                    '&z=' + z + '&output=embed';
                if (frame.getAttribute('src') !== targetSrc) {
                    frame.setAttribute('src', targetSrc);
                }
                frame.classList.remove('d-none');
            }
        }

        if (config.googlePlaceholderId) {
            const placeholder = document.getElementById(config.googlePlaceholderId);
            if (placeholder) {
                placeholder.classList.add('d-none');
            }
        }

        if (config.googleOpenLinkId) {
            const link = document.getElementById(config.googleOpenLinkId);
            if (link) {
                link.href = 'https://www.google.com/maps?q=' + fixedLat + ',' + fixedLng;
                link.classList.remove('disabled');
            }
        }
    }

    function initPickerMap(config) {
        const mapEl = document.getElementById(config.mapId);
        if (!mapEl || typeof L === 'undefined') return;

        const latInput = document.getElementById(config.latInputId);
        const lngInput = document.getElementById(config.lngInputId);
        const radiusSelect = config.radiusSelectId ? document.getElementById(config.radiusSelectId) : null;
        const categorySelect = config.categorySelectId ? document.getElementById(config.categorySelectId) : null;
        const detectBtn = document.getElementById(config.detectBtnId);
        const confirmBtn = config.confirmBtnId ? document.getElementById(config.confirmBtnId) : null;
        const statusEl = document.getElementById(config.statusElId);
        const coordsDisplayEl = config.coordsDisplayId ? document.getElementById(config.coordsDisplayId) : null;
        const submitBtn = config.submitBtnId ? document.getElementById(config.submitBtnId) : null;
        const helperCountEl = config.helperCountId ? document.getElementById(config.helperCountId) : null;

        const initialLat = latInput && latInput.value ? parseFloat(latInput.value) : 13.0827;
        const initialLng = lngInput && lngInput.value ? parseFloat(lngInput.value) : 80.2707;
        const hasInitial = Boolean(latInput && latInput.value && lngInput && lngInput.value);

        const map = L.map(config.mapId).setView([initialLat, initialLng], hasInitial ? 15 : 4);
        attachStreetTiles(map);

        let marker = null;
        let radiusCircle = null;
        let helperMarkersLayer = L.layerGroup().addTo(map);
        let locationConfirmed = hasInitial;

        function setStatus(message, type) {
            if (!statusEl) return;
            statusEl.className = 'alert py-2 px-3 small mb-3 alert-' + (type || 'info');
            statusEl.textContent = message;
            statusEl.classList.remove('d-none');
        }

        function getRadiusKm() {
            if (radiusSelect && radiusSelect.value) {
                return Math.min(parseInt(radiusSelect.value, 10) || 5, 10);
            }
            return Math.min(parseInt(config.initialRadiusKm || '5', 10) || 5, 10);
        }

        function updateCoordsDisplay(lat, lng) {
            if (coordsDisplayEl) {
                coordsDisplayEl.textContent = 'Selected coordinates: ' + lat.toFixed(6) + ', ' + lng.toFixed(6);
            }
        }

        function updateDiscovery() {
            if (!config.discoverUrl || !latInput || !lngInput || !latInput.value || !lngInput.value) {
                return;
            }
            const params = new URLSearchParams({
                lat: latInput.value,
                lng: lngInput.value,
                radius: String(getRadiusKm())
            });
            if (categorySelect && categorySelect.value) {
                params.set('category', categorySelect.value);
            }

            fetch(config.discoverUrl + '?' + params.toString(), {
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            })
                .then(function (resp) {
                    if (!resp.ok) throw new Error('Failed to check nearby helpers');
                    return resp.json();
                })
                .then(function (data) {
                    helperMarkersLayer.clearLayers();
                    if (helperCountEl) {
                        helperCountEl.textContent =
                            data.helpers_count +
                            ' eligible online helper(s) found within ' +
                            data.radius_km +
                            ' KM.';
                    }
                    (data.approx_helpers || []).forEach(function (h) {
                        L.circleMarker([h.lat, h.lng], {
                            radius: 8,
                            color: '#d97706',
                            fillColor: '#f59e0b',
                            fillOpacity: 0.7
                        })
                            .bindPopup(
                                '<strong>Nearby Helper</strong><br>' +
                                (h.area ? h.area + '<br>' : '') +
                                'Approx. ' + h.distance_km + ' km away'
                            )
                            .addTo(helperMarkersLayer);
                    });
                })
                .catch(function () {
                    if (helperCountEl) {
                        helperCountEl.textContent = 'Could not preview nearby helpers right now.';
                    }
                });
        }

        function placeOrMoveMarker(lat, lng, zoomLevel) {
            const fixedLat = parseFloat(lat.toFixed(6));
            const fixedLng = parseFloat(lng.toFixed(6));

            if (latInput) latInput.value = fixedLat.toFixed(6);
            if (lngInput) lngInput.value = fixedLng.toFixed(6);
            updateCoordsDisplay(fixedLat, fixedLng);
            updateGoogleMapsEmbed(config, fixedLat, fixedLng, zoomLevel || 16);

            if (!marker) {
                marker = L.marker([fixedLat, fixedLng], { draggable: true }).addTo(map);
                marker.on('dragend', function (e) {
                    const pos = e.target.getLatLng();
                    locationConfirmed = false;
                    if (submitBtn && config.requireConfirm) submitBtn.disabled = true;
                    placeOrMoveMarker(pos.lat, pos.lng);
                    setStatus('Pin adjusted manually. Click "Confirm Location" before submitting.', 'warning');
                });
            } else {
                marker.setLatLng([fixedLat, fixedLng]);
            }

            if (config.showRadiusCircle) {
                const radiusMeters = getRadiusKm() * 1000;
                if (!radiusCircle) {
                    radiusCircle = L.circle([fixedLat, fixedLng], {
                        radius: radiusMeters,
                        color: '#271b66',
                        fillColor: '#0d9488',
                        fillOpacity: 0.12
                    }).addTo(map);
                } else {
                    radiusCircle.setLatLng([fixedLat, fixedLng]);
                    radiusCircle.setRadius(radiusMeters);
                }
            }

            if (zoomLevel) {
                map.setView([fixedLat, fixedLng], zoomLevel);
            } else {
                map.panTo([fixedLat, fixedLng]);
            }

            updateDiscovery();
        }

        if (hasInitial) {
            placeOrMoveMarker(initialLat, initialLng, 15);
        }

        map.on('click', function (e) {
            locationConfirmed = false;
            if (submitBtn && config.requireConfirm) submitBtn.disabled = true;
            placeOrMoveMarker(e.latlng.lat, e.latlng.lng, Math.max(map.getZoom(), 15));
            setStatus('Location pinned manually on map. Click "Confirm Location" to proceed.', 'info');
        });

        if (radiusSelect) {
            radiusSelect.addEventListener('change', function () {
                if (latInput && latInput.value && lngInput && lngInput.value) {
                    placeOrMoveMarker(parseFloat(latInput.value), parseFloat(lngInput.value));
                }
            });
        }

        if (categorySelect) {
            categorySelect.addEventListener('change', updateDiscovery);
        }

        if (detectBtn) {
            detectBtn.addEventListener('click', function () {
                if (!navigator.geolocation) {
                    setStatus(
                        'Your browser does not support GPS geolocation. Please click directly on the map to choose your location manually.',
                        'warning'
                    );
                    return;
                }

                setStatus('Requesting location permission from your browser...', 'info');
                navigator.geolocation.getCurrentPosition(
                    function (position) {
                        const lat = position.coords.latitude;
                        const lng = position.coords.longitude;
                        const accuracy = Math.round(position.coords.accuracy || 0);
                        locationConfirmed = false;
                        if (submitBtn && config.requireConfirm) submitBtn.disabled = true;

                        placeOrMoveMarker(lat, lng, 16);
                        setStatus(
                            'Location detected (GPS accuracy ~' +
                            accuracy +
                            'm). Drag the pin if needed, then click "Confirm Location".',
                            'success'
                        );
                    },
                    function (error) {
                        if (error.code === error.PERMISSION_DENIED) {
                            setStatus(
                                'Location permission was denied. You can allow location access in your browser settings and retry, or click directly on the map to set your location manually.',
                                'danger'
                            );
                        } else if (error.code === error.POSITION_UNAVAILABLE) {
                            setStatus(
                                'GPS signal is unavailable right now. Please click on the map to pick your location manually.',
                                'warning'
                            );
                        } else {
                            setStatus(
                                'Location detection timed out. Please retry or click on the map to adjust your location manually.',
                                'warning'
                            );
                        }
                    },
                    { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 }
                );
            });
        }

        if (confirmBtn) {
            confirmBtn.addEventListener('click', function () {
                if (!latInput || !lngInput || !latInput.value || !lngInput.value) {
                    setStatus('Please detect your GPS location or click on the map first.', 'danger');
                    return;
                }
                locationConfirmed = true;
                if (submitBtn) submitBtn.disabled = false;
                setStatus('Location confirmed! Complete the request details below and submit.', 'success');
            });
        }

        if (submitBtn && config.requireConfirm && !locationConfirmed) {
            submitBtn.disabled = true;
        }
    }

    function initReadOnlyLocationMap() {
        const mapEl = document.getElementById('readonly-nearby-map');
        if (!mapEl || typeof L === 'undefined') return;

        const lat = parseFloat(mapEl.getAttribute('data-lat'));
        const lng = parseFloat(mapEl.getAttribute('data-lng'));
        const title = mapEl.getAttribute('data-title') || 'Confirmed Help Location';
        const radiusKm = Math.min(parseInt(mapEl.getAttribute('data-radius-km') || '5', 10) || 5, 10);
        if (Number.isNaN(lat) || Number.isNaN(lng)) return;

        const zoomLevel = radiusKm >= 10 ? 12 : (radiusKm >= 7 ? 13 : 14);
        const map = L.map('readonly-nearby-map').setView([lat, lng], zoomLevel);
        attachStreetTiles(map);

        L.circle([lat, lng], {
            radius: radiusKm * 1000,
            color: '#271b66',
            fillColor: '#0d9488',
            fillOpacity: 0.14
        }).addTo(map);

        L.marker([lat, lng]).addTo(map).bindPopup('<strong>' + title + '</strong><br>Search Radius: ' + radiusKm + ' KM').openPopup();

        updateGoogleMapsEmbed({
            googleFrameId: 'readonly-google-map-frame',
            googleOpenLinkId: 'readonly-google-open-link'
        }, lat, lng, 16);
    }

    function initExpansionCountdowns() {
        document.querySelectorAll('[data-expansion-countdown]').forEach(function (el) {
            let remaining = parseInt(el.getAttribute('data-expansion-countdown') || '0', 10);
            if (remaining <= 0) return;

            function formatSecs(secs) {
                const m = Math.floor(secs / 60);
                const s = secs % 60;
                return (m > 0 ? m + 'm ' : '') + s + 's';
            }

            el.textContent = formatSecs(remaining);
            const timer = window.setInterval(function () {
                remaining -= 1;
                if (remaining <= 0) {
                    window.clearInterval(timer);
                    el.textContent = 'Ready — refreshing...';
                    window.location.reload();
                } else {
                    el.textContent = formatSecs(remaining);
                }
            }, 1000);
        });
    }

    function initLiveArrivalTracker() {
        const container = document.getElementById('live-arrival-tracker');
        const mapEl = document.getElementById('live-tracking-map');
        if (!container || !mapEl || typeof L === 'undefined') return;

        const statusUrl = container.getAttribute('data-status-url');
        const updateUrl = container.getAttribute('data-update-url');
        const csrfToken = container.getAttribute('data-csrf-token');
        const isHelper = container.getAttribute('data-is-helper') === '1';
        const seekerLat = parseFloat(container.getAttribute('data-seeker-lat'));
        const seekerLng = parseFloat(container.getAttribute('data-seeker-lng'));
        if (Number.isNaN(seekerLat) || Number.isNaN(seekerLng)) return;

        const helperName = container.getAttribute('data-helper-name') || 'Helper';
        const helperInitials = container.getAttribute('data-helper-initials') || 'H';

        const subtitleEl = document.getElementById('tracker-subtitle');
        const etaTextEl = document.getElementById('tracker-eta-text');
        const distTextEl = document.getElementById('tracker-dist-text');
        const lastUpdatedEl = document.getElementById('tracker-last-updated');
        const feedbackEl = document.getElementById('helper-tracking-feedback');
        const startBtn = document.getElementById('btn-start-live-tracking');
        const stopBtn = document.getElementById('btn-stop-live-tracking');
        const pingBtn = document.getElementById('btn-ping-gps-once');

        const map = L.map('live-tracking-map').setView([seekerLat, seekerLng], 15);
        attachStreetTiles(map);

        const destIcon = L.divIcon({
            className: 'th-dest-pin-wrap',
            html: '<div class="th-dest-pin"><i class="bi bi-geo-alt-fill"></i></div>',
            iconSize: [34, 34],
            iconAnchor: [17, 30]
        });
        L.marker([seekerLat, seekerLng], { icon: destIcon })
            .addTo(map)
            .bindPopup('<strong>Help Destination</strong>');

        const helperIcon = L.divIcon({
            className: 'th-helper-pin-wrap',
            html: '<div class="th-helper-live-pin" title="' + helperName + '"><i class="bi bi-person-walking"></i></div>',
            iconSize: [40, 40],
            iconAnchor: [20, 20]
        });

        let helperMarker = null;
        let routeLine = null;
        let currentPos = null;
        let animFrameId = null;
        let watchId = null;
        let lastPostAt = 0;
        let hasFitBoundsOnce = false;

        const STAGE_ORDER = ['accepted', 'on_the_way', 'arriving_soon', 'arrived'];

        function updateStepper(stage) {
            const idx = Math.max(0, STAGE_ORDER.indexOf(stage || 'accepted'));
            container.querySelectorAll('.th-arrival-step').forEach(function (stepEl) {
                const stepName = stepEl.getAttribute('data-step');
                const sIdx = STAGE_ORDER.indexOf(stepName);
                stepEl.classList.toggle('is-done', sIdx < idx);
                stepEl.classList.toggle('is-current', sIdx === idx);
            });
        }

        function animateHelperMarker(targetLat, targetLng) {
            if (!helperMarker) {
                helperMarker = L.marker([targetLat, targetLng], { icon: helperIcon })
                    .addTo(map)
                    .bindPopup('<strong>' + helperName + '</strong><br>Arriving to help');
                currentPos = { lat: targetLat, lng: targetLng };
                routeLine = L.polyline(
                    [[targetLat, targetLng], [seekerLat, seekerLng]],
                    { color: '#4c32a8', weight: 4, dashArray: '8, 8', opacity: 0.85 }
                ).addTo(map);
                if (!hasFitBoundsOnce) {
                    hasFitBoundsOnce = true;
                    map.fitBounds(routeLine.getBounds(), { padding: [45, 45], maxZoom: 16 });
                }
                return;
            }

            if (animFrameId) {
                window.cancelAnimationFrame(animFrameId);
            }
            const startLat = currentPos ? currentPos.lat : targetLat;
            const startLng = currentPos ? currentPos.lng : targetLng;
            const startTime = performance.now();
            const duration = 900;

            function step(now) {
                const t = Math.min(1, (now - startTime) / duration);
                const ease = 1 - Math.pow(1 - t, 3);
                const lat = startLat + (targetLat - startLat) * ease;
                const lng = startLng + (targetLng - startLng) * ease;
                currentPos = { lat: lat, lng: lng };
                helperMarker.setLatLng([lat, lng]);
                if (routeLine) {
                    routeLine.setLatLngs([[lat, lng], [seekerLat, seekerLng]]);
                }
                if (t < 1) {
                    animFrameId = window.requestAnimationFrame(step);
                }
            }
            animFrameId = window.requestAnimationFrame(step);
        }

        function applyTrackingState(data) {
            if (!data || !data.ok) return;
            updateStepper(data.arrival_stage);

            if (etaTextEl) {
                if (data.arrival_stage === 'arrived') {
                    etaTextEl.textContent = 'Arrived!';
                } else if (data.eta_minutes !== null && data.eta_minutes !== undefined) {
                    etaTextEl.textContent = data.eta_minutes === 0
                        ? 'Arrived!'
                        : '~' + data.eta_minutes + ' min' + (data.eta_minutes === 1 ? '' : 's') + ' away';
                } else {
                    etaTextEl.textContent = data.arrival_stage_label || 'Helper Accepted';
                }
            }

            if (distTextEl) {
                if (data.distance_km !== null && data.distance_km !== undefined) {
                    distTextEl.textContent = data.distance_km < 1
                        ? Math.round(data.distance_km * 1000) + ' m'
                        : data.distance_km.toFixed(2) + ' km';
                } else {
                    distTextEl.textContent = '--';
                }
            }

            if (subtitleEl) {
                if (data.arrival_stage === 'arrived') {
                    subtitleEl.textContent = helperName + ' has arrived at the help location.';
                } else if (data.tracking_active) {
                    subtitleEl.textContent = helperName + ' is sharing live arriving location';
                } else {
                    subtitleEl.textContent = 'Waiting for ' + helperName + ' to start live arrival sharing';
                }
            }

            if (lastUpdatedEl) {
                if (data.updated_seconds_ago !== null && data.updated_seconds_ago !== undefined) {
                    lastUpdatedEl.textContent = data.updated_seconds_ago < 8
                        ? 'Live GPS updated just now'
                        : 'Last GPS update ' + data.updated_seconds_ago + 's ago';
                } else {
                    lastUpdatedEl.textContent = 'Live updates refresh automatically every 4 seconds.';
                }
            }

            if (data.helper_lat !== null && data.helper_lng !== null && (data.tracking_active || data.arrival_stage === 'arrived')) {
                animateHelperMarker(data.helper_lat, data.helper_lng);
            } else if (helperMarker) {
                map.removeLayer(helperMarker);
                if (routeLine) map.removeLayer(routeLine);
                helperMarker = null;
                routeLine = null;
                hasFitBoundsOnce = false;
            }

            if (isHelper && startBtn && stopBtn) {
                const liveOn = Boolean(watchId !== null || data.tracking_active);
                startBtn.classList.toggle('d-none', liveOn);
                stopBtn.classList.toggle('d-none', !liveOn);
            }
        }

        // Initial render from server attributes
        const initLat = parseFloat(container.getAttribute('data-helper-lat'));
        const initLng = parseFloat(container.getAttribute('data-helper-lng'));
        const initActive = container.getAttribute('data-tracking-active') === '1';
        const initStage = container.getAttribute('data-arrival-stage') || 'accepted';
        updateStepper(initStage);
        if (!Number.isNaN(initLat) && !Number.isNaN(initLng) && (initActive || initStage === 'arrived')) {
            animateHelperMarker(initLat, initLng);
        }

        function pollStatus() {
            if (!statusUrl) return;
            fetch(statusUrl, { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
                .then(function (resp) { return resp.ok ? resp.json() : null; })
                .then(function (data) { if (data) applyTrackingState(data); })
                .catch(function () {});
        }

        pollStatus();
        window.setInterval(pollStatus, 4000);

        if (isHelper && updateUrl) {
            function sendTrackingUpdate(payload) {
                return fetch(updateUrl, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': csrfToken,
                        'X-Requested-With': 'XMLHttpRequest'
                    },
                    body: JSON.stringify(payload)
                })
                    .then(function (resp) { return resp.json(); })
                    .then(function (data) {
                        if (data && data.ok) {
                            applyTrackingState(data);
                            if (feedbackEl) {
                                feedbackEl.textContent = 'Live status synced (' + data.arrival_stage_label + ').';
                            }
                        } else if (feedbackEl && data && data.error) {
                            feedbackEl.textContent = data.error;
                        }
                    })
                    .catch(function () {
                        if (feedbackEl) feedbackEl.textContent = 'Could not update tracking right now.';
                    });
            }

            let watchId = null;
            let lastPostAt = 0;
            let wakeLockSentinel = null;

            async function requestScreenWakeLock() {
                try {
                    if ('wakeLock' in navigator && !wakeLockSentinel) {
                        wakeLockSentinel = await navigator.wakeLock.request('screen');
                    }
                } catch (e) {}
            }

            function releaseScreenWakeLock() {
                if (wakeLockSentinel) {
                    try { wakeLockSentinel.release(); } catch (e) {}
                    wakeLockSentinel = null;
                }
            }

            if (startBtn) {
                startBtn.addEventListener('click', function () {
                    if (!navigator.geolocation) {
                        if (feedbackEl) feedbackEl.textContent = 'Browser geolocation is not supported on this device.';
                        return;
                    }
                    if (feedbackEl) feedbackEl.textContent = 'Starting live GPS sharing...';
                    requestScreenWakeLock();
                    watchId = navigator.geolocation.watchPosition(
                        function (pos) {
                            const now = Date.now();
                            if (now - lastPostAt < 3500) return;
                            lastPostAt = now;
                            sendTrackingUpdate({
                                lat: pos.coords.latitude.toFixed(6),
                                lng: pos.coords.longitude.toFixed(6)
                            });
                        },
                        function () {
                            if (feedbackEl) feedbackEl.textContent = 'Unable to read live GPS. Please allow location permission in your browser.';
                        },
                        { enableHighAccuracy: true, maximumAge: 3000, timeout: 12000 }
                    );
                    startBtn.classList.add('d-none');
                    if (stopBtn) stopBtn.classList.remove('d-none');
                });
            }

            if (stopBtn) {
                stopBtn.addEventListener('click', function () {
                    if (watchId !== null && navigator.geolocation) {
                        navigator.geolocation.clearWatch(watchId);
                        watchId = null;
                    }
                    releaseScreenWakeLock();
                    sendTrackingUpdate({ action: 'stop' });
                });
            }

            if (pingBtn) {
                pingBtn.addEventListener('click', function () {
                    if (!navigator.geolocation) return;
                    if (feedbackEl) feedbackEl.textContent = 'Fetching current GPS position...';
                    navigator.geolocation.getCurrentPosition(
                        function (pos) {
                            sendTrackingUpdate({
                                lat: pos.coords.latitude.toFixed(6),
                                lng: pos.coords.longitude.toFixed(6)
                            });
                        },
                        function () {
                            if (feedbackEl) feedbackEl.textContent = 'GPS unavailable or permission denied.';
                        },
                        { enableHighAccuracy: true, timeout: 10000 }
                    );
                });
            }

            container.querySelectorAll('[data-stage-btn]').forEach(function (btn) {
                btn.addEventListener('click', function () {
                    sendTrackingUpdate({ stage: btn.getAttribute('data-stage-btn') });
                });
            });
        }
    }

    window.ThunaivanNearby = {
        initPickerMap: initPickerMap,
        initReadOnlyLocationMap: initReadOnlyLocationMap,
        initLiveArrivalTracker: initLiveArrivalTracker
    };

    function initQuickPresets() {
        const chips = document.querySelectorAll('.th-preset-chip');
        if (!chips.length) return;
        const titleInput = document.getElementById('id_title');
        const descInput = document.getElementById('id_description');
        const catSelect = document.getElementById('id_category');
        const urgencySelect = document.getElementById('id_urgency_level');

        chips.forEach(function (chip) {
            chip.addEventListener('click', function () {
                chips.forEach(function (c) { c.classList.remove('active'); });
                chip.classList.add('active');
                if (titleInput) titleInput.value = chip.getAttribute('data-preset-title') || '';
                if (descInput) descInput.value = chip.getAttribute('data-preset-desc') || '';
                const urg = chip.getAttribute('data-preset-urgency');
                if (urgencySelect && urg) urgencySelect.value = urg;
                const targetCat = (chip.getAttribute('data-preset-cat') || '').toLowerCase();
                if (catSelect && targetCat) {
                    for (let i = 0; i < catSelect.options.length; i += 1) {
                        if ((catSelect.options[i].text || '').toLowerCase().indexOf(targetCat) !== -1) {
                            catSelect.selectedIndex = i;
                            break;
                        }
                    }
                }
            });
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        initReadOnlyLocationMap();
        initLiveArrivalTracker();
        initExpansionCountdowns();
        initQuickPresets();
    });
})();
