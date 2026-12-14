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
