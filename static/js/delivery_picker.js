(() => {
    const root = document.querySelector("[data-delivery-picker]");
    if (!root) return;

    const mapNode = root.querySelector("[data-picker-map]");
    const latInput = document.getElementById("id_delivery_latitude");
    const lonInput = document.getElementById("id_delivery_longitude");
    const hint = root.querySelector("[data-picker-hint]");
    const clearButton = root.querySelector("[data-picker-clear]");
    const addressInput = document.getElementById("id_delivery_address");
    const originalAddress = addressInput ? addressInput.value : "";
    let lookup = 0;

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

    const fillAddress = async (lat, lng) => {
        if (!addressInput) return;
        const mine = (lookup += 1);
        if (hint) hint.textContent = "Buscando la dirección de este punto…";
        try {
            const response = await fetch(
                "https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=18&addressdetails=1&accept-language=es" +
                    `&lat=${lat.toFixed(6)}&lon=${lng.toFixed(6)}`,
                { headers: { Accept: "application/json" } },
            );
            if (!response.ok) throw new Error("direccion");
            const data = await response.json();
            if (mine !== lookup) return;
            const found = data.address || {};
            const street = [found.road, found.house_number].filter(Boolean).join(" ");
            const area = found.neighbourhood || found.suburb || found.quarter;
            const city = found.city || found.town || found.village || found.municipality;
            const parts = [street, area, city].filter(Boolean);
            if (!street || !parts.length) throw new Error("direccion");
            addressInput.value = parts.join(", ");
            addressInput.dispatchEvent(new Event("input", { bubbles: true }));
            if (hint) {
                hint.textContent =
                    "Dirección tomada del punto marcado. Puedes ajustarla antes de enviar el pedido.";
            }
        } catch (error) {
            if (mine !== lookup) return;
            if (hint) {
                hint.textContent =
                    "Marcamos el punto, pero no pudimos leer la dirección. Escríbela o ajústala.";
            }
        }
    };

    const setPoint = (lng, lat, lookupAddress = true) => {
        latInput.value = lat.toFixed(6);
        lonInput.value = lng.toFixed(6);
        marker.setLngLat([lng, lat]);
        if (!placed) {
            marker.addTo(map);
            placed = true;
        }
        if (hint) hint.textContent = "Punto marcado. Puedes arrastrarlo para ajustarlo.";
        if (clearButton) clearButton.hidden = false;
        if (lookupAddress) fillAddress(lat, lng);
    };

    const clearPoint = () => {
        lookup += 1;
        if (addressInput) addressInput.value = originalAddress;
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
    const locateAddress = async () => {
        const text = addressInput ? addressInput.value.trim() : "";
        if (!text) return;
        try {
            const response = await fetch(
                "https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&countrycodes=co&bounded=1" +
                    "&viewbox=-75.70,2.25,-75.55,2.14&accept-language=es&q=" +
                    encodeURIComponent(text),
                { headers: { Accept: "application/json" } },
            );
            if (!response.ok) return;
            const results = await response.json();
            if (!Array.isArray(results) || !results.length) return;
            if (latInput.value || lonInput.value) return;
            const found = [Number(results[0].lon), Number(results[0].lat)];
            if (!found.every(Number.isFinite)) return;
            setPoint(found[0], found[1], false);
            map.setCenter(found);
            if (hint) {
                hint.textContent =
                    "Ubicamos tu dirección en el mapa. Arrastra el punto si no es exacto.";
            }
        } catch (error) {
            /* sin punto inicial: el cliente puede marcarlo */
        }
    };

    if (Number.isFinite(lat) && Number.isFinite(lng)) {
        setPoint(lng, lat, false);
        map.setCenter([lng, lat]);
        if (hint) {
            hint.textContent =
                "Este es el punto de tu dirección guardada. Arrástralo para cambiarlo solo en este pedido.";
        }
    } else {
        locateAddress();
    }
})();
