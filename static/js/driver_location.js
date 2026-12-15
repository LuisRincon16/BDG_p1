(() => {
    const root = document.querySelector("[data-driver-location]");
    if (!root) return;

    const active = root.dataset.active === "true";
    if (!active) {
        root.hidden = true;
        return;
    }

    const endpoint = root.dataset.url;
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
    const titleNode = root.querySelector("[data-location-title]");
    const copyNode = root.querySelector("[data-location-copy]");
    const retryButton = root.querySelector("[data-location-retry]");
    const demoButton = root.querySelector("[data-location-demo]");

    const setStatus = (title, copy, canRetry = false) => {
        if (titleNode) titleNode.textContent = title;
        if (copyNode) copyNode.textContent = copy;
        if (retryButton) retryButton.hidden = !canRetry;
    };

    if (!("geolocation" in navigator)) {
        root.hidden = false;
        setStatus(
            "Ubicación no disponible",
            "Este navegador no puede compartir tu ubicación. Usa un navegador actualizado.",
        );
        return;
    }

    const MIN_INTERVAL = 15000;
    const MIN_DISTANCE = 10;
    let watchId = null;
    let latestPosition = null;
    let lastSentAt = 0;
    let lastSentPosition = null;
    let sending = false;
    let stopped = false;

    const distance = (first, second) => {
        const radians = Math.PI / 180;
        const latitude = (second.latitude - first.latitude) * radians;
        const longitude = (second.longitude - first.longitude) * radians;
        const a =
            Math.sin(latitude / 2) ** 2 +
            Math.cos(first.latitude * radians) *
                Math.cos(second.latitude * radians) *
                Math.sin(longitude / 2) ** 2;
        return 6371000 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    };

    const send = (position, force = false) => {
        if (!position || sending || stopped) return;

        const now = Date.now();
        if (!force && now - lastSentAt < MIN_INTERVAL) return;
        if (
            !force &&
            lastSentPosition &&
            distance(lastSentPosition, position.coords) < MIN_DISTANCE
        ) {
            return;
        }

        sending = true;
        const body = new URLSearchParams({
            latitude: String(position.coords.latitude),
            longitude: String(position.coords.longitude),
        });

        fetch(endpoint, {
            method: "POST",
            headers: {
                "X-CSRFToken": csrfToken,
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            },
            body,
        })
            .then((response) => {
                if (response.status === 409) {
                    stopped = true;
                    root.hidden = true;
                    return;
                }
                if (!response.ok) throw new Error("No se pudo enviar la ubicación.");
                lastSentAt = Date.now();
                lastSentPosition = {
                    latitude: position.coords.latitude,
                    longitude: position.coords.longitude,
                };
                setStatus(
                    "Compartiendo ubicación",
                    "Tus clientes con un pedido asignado pueden ver tu recorrido.",
                );
            })
            .catch(() => {
                setStatus(
                    "No pudimos enviar tu ubicación",
                    "Revisa tu conexión. Seguiremos intentando mientras estés en turno.",
                    true,
                );
            })
            .finally(() => {
                sending = false;
            });
    };

    const handlePosition = (position) => {
        latestPosition = position;
        root.hidden = false;
        if (retryButton) retryButton.hidden = true;
        send(position);
    };

    const handleError = (error) => {
        root.hidden = false;
        if (error.code === 1) {
            setStatus(
                "Activa la ubicación",
                "Tu navegador bloqueó la ubicación. Habilítala para que tus clientes puedan seguir el pedido.",
                true,
            );
            return;
        }
        setStatus(
            "Buscando ubicación",
            "Estamos esperando la señal del GPS. Mantén la ubicación activa.",
        );
    };

    const start = () => {
        if (watchId !== null) {
            navigator.geolocation.clearWatch(watchId);
        }
        root.hidden = false;
        setStatus(
            "Activando ubicación",
            "Permite el acceso a tu ubicación para compartirla con tus clientes.",
        );
        watchId = navigator.geolocation.watchPosition(handlePosition, handleError, {
            enableHighAccuracy: true,
            maximumAge: 5000,
            timeout: 20000,
        });
    };

    const DEMO_WAYPOINTS = [
        [2.19850, -75.63100],
        [2.19760, -75.62950],
        [2.19650, -75.62850],
        [2.19520, -75.62740],
        [2.19400, -75.62620],
        [2.19310, -75.62500],
    ];
    const DEMO_STEPS_PER_LEG = 8;
    const DEMO_INTERVAL = 3000;
    let demoTimer = null;

    const demoPath = () => {
        const path = [];
        for (let i = 0; i < DEMO_WAYPOINTS.length - 1; i += 1) {
            const [lat1, lon1] = DEMO_WAYPOINTS[i];
            const [lat2, lon2] = DEMO_WAYPOINTS[i + 1];
            for (let step = 0; step < DEMO_STEPS_PER_LEG; step += 1) {
                const t = step / DEMO_STEPS_PER_LEG;
                path.push([lat1 + (lat2 - lat1) * t, lon1 + (lon2 - lon1) * t]);
            }
        }
        path.push(DEMO_WAYPOINTS[DEMO_WAYPOINTS.length - 1]);
        return path;
    };

    const stopDemo = () => {
        if (demoTimer === null) return;
        clearInterval(demoTimer);
        demoTimer = null;
        if (demoButton) demoButton.textContent = "Simular recorrido";
        start();
    };

    const startDemo = () => {
        if (watchId !== null) {
            navigator.geolocation.clearWatch(watchId);
            watchId = null;
        }
        const path = demoPath();
        let index = 0;
        if (demoButton) demoButton.textContent = "Detener simulación";
        setStatus(
            "Simulación activa",
            "Se envía una ruta de ejemplo cada pocos segundos. El cliente ve el recorrido en su mapa.",
        );
        const tick = () => {
            const [latitude, longitude] = path[Math.min(index, path.length - 1)];
            index += 1;
            const position = { coords: { latitude, longitude } };
            latestPosition = position;
            root.hidden = false;
            send(position, true);
            if (index >= path.length) {
                clearInterval(demoTimer);
                demoTimer = setInterval(() => send(latestPosition, true), DEMO_INTERVAL);
            }
        };
        tick();
        demoTimer = setInterval(tick, DEMO_INTERVAL);
    };

    demoButton?.addEventListener("click", () => {
        if (demoTimer === null) startDemo();
        else stopDemo();
    });
    retryButton?.addEventListener("click", start);
    document.addEventListener("visibilitychange", () => {
        if (!document.hidden && latestPosition && demoTimer === null) send(latestPosition, true);
    });
    setInterval(() => {
        if (latestPosition) send(latestPosition, true);
    }, 20000);
    start();
})();
