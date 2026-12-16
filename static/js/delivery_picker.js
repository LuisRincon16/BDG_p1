(() => {
    const root = document.querySelector("[data-delivery-picker]");
    if (!root) return;

    const mapNode = root.querySelector("[data-picker-map]");
    const latInput = document.getElementById("id_delivery_latitude");
    const lonInput = document.getElementById("id_delivery_longitude");
    const hint = root.querySelector("[data-picker-hint]");
    const clearButton = root.querySelector("[data-picker-clear]");

    if (!window.maplibregl || !mapNode || !latInput || !lonInput) {
        root.hidden = true;
        return;
    }

    const center = [Number(root.dataset.lng), Number(root.dataset.lat)];
    const map = new maplibregl.Map({
        container: mapNode,
        style: root.dataset.style,
        center,
        zoom: 14,
        attributionControl: false,
    });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
    map.addControl(
        new maplibregl.AttributionControl({
            compact: true,
            customAttribution: root.dataset.attribution,
        }),
        "bottom-right",
    );

    const element = document.createElement("div");
    element.className = "picker-marker";
    const marker = new maplibregl.Marker({ element, draggable: true });
    let placed = false;

    const setPoint = (lng, lat) => {
        latInput.value = lat.toFixed(6);
        lonInput.value = lng.toFixed(6);
        marker.setLngLat([lng, lat]);
        if (!placed) {
            marker.addTo(map);
            placed = true;
        }
        if (hint) hint.textContent = "Punto marcado. Puedes arrastrarlo para ajustarlo.";
        if (clearButton) clearButton.hidden = false;
    };

    const clearPoint = () => {
        latInput.value = "";
        lonInput.value = "";
        if (placed) {
            marker.remove();
            placed = false;
        }
        if (hint) hint.textContent = "Toca el mapa para marcar dónde entregamos tu pedido.";
        if (clearButton) clearButton.hidden = true;
    };

    map.on("click", (event) => setPoint(event.lngLat.lng, event.lngLat.lat));
    marker.on("dragend", () => {
        const { lng, lat } = marker.getLngLat();
        setPoint(lng, lat);
    });
    clearButton?.addEventListener("click", clearPoint);
    map.on("load", () => map.resize());

    const lat = parseFloat(latInput.value);
    const lng = parseFloat(lonInput.value);
    if (Number.isFinite(lat) && Number.isFinite(lng)) {
        setPoint(lng, lat);
        map.setCenter([lng, lat]);
    }
})();
