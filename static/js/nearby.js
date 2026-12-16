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

    window.ThunaivanNearby = {
        initPickerMap: initPickerMap,
        initReadOnlyLocationMap: initReadOnlyLocationMap
    };

    document.addEventListener('DOMContentLoaded', function () {
        initReadOnlyLocationMap();
        initExpansionCountdowns();
    });
})();
