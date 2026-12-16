(() => {
    const trackers = [...document.querySelectorAll("[data-order-tracker]")];
    if (!trackers.length) return;

    const formatUpdated = (value) => {
        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return "";
        return `Ubicación actualizada a las ${date.toLocaleTimeString("es-CO", {
            hour: "2-digit",
            minute: "2-digit",
        })}`;
    };

    const mapsUrl = (latitude, longitude) =>
        `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
            `${latitude},${longitude}`,
        )}`;

    const remainingRoute = (coordinates, driver) => {
        let nearest = 0;
        let best = Infinity;
        coordinates.forEach((point, index) => {
            const d = (point[0] - driver[0]) ** 2 + (point[1] - driver[1]) ** 2;
            if (d < best) {
                best = d;
                nearest = index;
            }
        });
        const next = coordinates[nearest + 1];
        if (next) {
            const here = coordinates[nearest];
            const passed =
                (driver[0] - here[0]) * (next[0] - here[0]) +
                    (driver[1] - here[1]) * (next[1] - here[1]) >
                0;
            if (passed) nearest += 1;
        }
        return [driver, ...coordinates.slice(nearest)];
    };

    const createMap = (node, latitude, longitude, onError) => {
        const map = new maplibregl.Map({
            container: node,
            style: node.dataset.mapStyle,
            center: [longitude, latitude],
            zoom: 16,
            attributionControl: false,
        });
        map.addControl(
            new maplibregl.NavigationControl({ showCompass: false }),
            "top-left",
        );
        map.addControl(
            new maplibregl.AttributionControl({
                compact: true,
                customAttribution: [
                    '<a href="https://maplibre.org/" target="_blank">MapLibre</a>',
                    node.dataset.mapAttribution,
                ],
            }),
            "bottom-right",
        );

        const element = document.createElement("div");
        element.className = "customer-map-marker";
        const marker = new maplibregl.Marker({ element })
            .setLngLat([longitude, latitude])
            .addTo(map);

        let errors = 0;
        map.on("error", () => {
            errors += 1;
            if (errors === 3) onError();
        });
        map.on("load", () => map.resize());
        return { map, marker };
    };

    trackers.forEach((tracker) => {
        const url = tracker.dataset.trackingUrl;
        const statusNode = tracker.querySelector("[data-tracker-status]");
        const hintNode = tracker.querySelector("[data-tracker-hint]");
        const driverNode = tracker.querySelector("[data-tracker-driver]");
        const nameNode = tracker.querySelector("[data-tracker-driver-name]");
        const mapNode = tracker.querySelector("[data-tracker-map]");
        const noteNode = tracker.querySelector("[data-tracker-note]");
        const updatedNode = tracker.querySelector("[data-tracker-updated]");
        const linkNode = tracker.querySelector("[data-tracker-map-link]");
        const state = {};
        let timer = null;
        let busy = false;

        const hideMap = () => {
            if (mapNode) mapNode.hidden = true;
            if (updatedNode) updatedNode.hidden = true;
            if (linkNode) linkNode.hidden = true;
        };

        const updateMap = (latitude, longitude) => {
            if (linkNode) {
                linkNode.href = mapsUrl(latitude, longitude);
                linkNode.hidden = false;
            }
            if (!window.maplibregl) {
                mapNode.hidden = true;
                return;
            }
            mapNode.hidden = false;
            if (!state.map) {
                state.map = createMap(mapNode, latitude, longitude, () => {
                    if (!noteNode) return;
                    noteNode.textContent =
                        "No pudimos dibujar el mapa. Abre la ubicación en Google Maps.";
                    noteNode.hidden = false;
                });
                return;
            }
            const { map, marker } = state.map;
            marker.setLngLat([longitude, latitude]);
            if (!map.getBounds().contains([longitude, latitude])) {
                map.panTo([longitude, latitude], { duration: 0 });
            }
        };

        const drawRoute = (data) => {
            if (!state.map || !data.route || !data.destination) return;
            const { map } = state.map;
            const coordinates = data.route.map(([lat, lon]) => [lon, lat]);
            const left = data.location
                ? remainingRoute(coordinates, [
                      data.location.longitude,
                      data.location.latitude,
                  ])
                : coordinates;
            const feature = {
                type: "Feature",
                geometry: { type: "LineString", coordinates: left },
            };
            const apply = () => {
                try {
                    const source = map.getSource("route");
                    if (source) {
                        source.setData(feature);
                    } else {
                        map.addSource("route", { type: "geojson", data: feature });
                        map.addLayer({
                            id: "route-line",
                            type: "line",
                            source: "route",
                            layout: { "line-cap": "round", "line-join": "round" },
                            paint: {
                                "line-color": "#e0261b",
                                "line-width": 4,
                                "line-opacity": 0.8,
                            },
                        });
                    }
                    if (!state.destination) {
                        const element = document.createElement("div");
                        element.className = "route-end-marker";
                        state.destination = new maplibregl.Marker({ element })
                            .setLngLat([
                                data.destination.longitude,
                                data.destination.latitude,
                            ])
                            .addTo(map);
                        const bounds = coordinates.reduce(
                            (box, point) => box.extend(point),
                            new maplibregl.LngLatBounds(coordinates[0], coordinates[0]),
                        );
                        map.fitBounds(bounds, { padding: 40, duration: 0, maxZoom: 17 });
                    }
                } catch (error) {
                    /* el mapa sigue mostrando solo al domiciliario */
                }
            };
            if (map.isStyleLoaded()) apply();
            else map.once("load", apply);
        };

        const update = (data) => {
            if (statusNode) {
                statusNode.textContent = data.status_display;
                statusNode.className = `panel-status panel-status-small panel-status-${data.status}`;
            }
            if (hintNode) hintNode.textContent = data.status_hint;

            if (driverNode) {
                driverNode.hidden = !data.driver;
                if (data.driver && nameNode) nameNode.textContent = data.driver.name;
            }

            if (!data.active) {
                hideMap();
                if (noteNode) noteNode.hidden = true;
                clearInterval(timer);
                return;
            }

            if (data.tracking && data.location) {
                updateMap(data.location.latitude, data.location.longitude);
                drawRoute(data);
                if (noteNode) {
                    noteNode.hidden = Boolean(window.maplibregl);
                    if (!window.maplibregl) {
                        noteNode.textContent =
                            "No pudimos cargar el mapa. Abre la ubicación en Google Maps.";
                    }
                }
                if (updatedNode) {
                    updatedNode.textContent = formatUpdated(data.location.updated_at);
                    updatedNode.hidden = false;
                }
                return;
            }

            hideMap();
            if (noteNode) {
                noteNode.textContent = data.driver
                    ? "Aún no vemos la ubicación del domiciliario. Se actualizará cuando la comparta."
                    : "El domiciliario se asigna cuando tu pedido esté listo.";
                noteNode.hidden = false;
            }
        };

        const poll = async () => {
            if (busy || document.hidden) return;
            busy = true;
            try {
                const response = await fetch(url, {
                    headers: { Accept: "application/json" },
                });
                if (!response.ok) return;
                update(await response.json());
            } catch (error) {
                if (noteNode) {
                    noteNode.textContent = "No pudimos actualizar la ubicación. Reintentando…";
                    noteNode.hidden = false;
                }
            } finally {
                busy = false;
            }
        };

        poll();
        timer = setInterval(poll, 10000);
        document.addEventListener("visibilitychange", () => {
            if (!document.hidden) poll();
        });
    });
})();
