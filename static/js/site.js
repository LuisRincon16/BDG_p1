// Marca en vivo los requisitos de la contraseña mientras se escribe.
document.querySelectorAll("[data-password-rules]").forEach((box) => {
    const [password, confirm] = box.closest("form").querySelectorAll('input[autocomplete="new-password"]');
    const rules = {
        length: (value) => value.length >= 8,
        mix: (value) => /\p{L}/u.test(value) && /\d/.test(value),
        match: (value) => value !== "" && value === confirm.value,
    };
    const update = () => box.querySelectorAll("[data-rule]").forEach((item) => {
        item.classList.toggle("is-met", rules[item.dataset.rule](password.value));
    });
    password.addEventListener("input", update);
    confirm.addEventListener("input", update);
    update();
});

// El servidor deja abierta la ventana que toca (nuevo, editar, eliminar);
// aquí se vuelve modal para bloquear y difuminar el fondo.
const modal = document.querySelector("dialog[data-modal][open]");
if (modal) {
    modal.close();
    modal.showModal();
    modal.addEventListener("close", () => history.replaceState(null, "", modal.dataset.closeUrl));
}

// Abre y cierra las ventanas de confirmación del domiciliario.
document.querySelectorAll("[data-open-dialog]").forEach((button) => {
    button.addEventListener("click", () => {
        const dialog = document.querySelector(button.dataset.openDialog);
        if (dialog && !dialog.open) dialog.showModal();
    });
});
document.querySelectorAll("[data-close-dialog]").forEach((button) => {
    button.addEventListener("click", () => button.closest("dialog")?.close());
});

const cartForm = document.querySelector("[data-cart-form]");
const updateButton = cartForm?.querySelector("[data-cart-update]");
const warning = cartForm?.querySelector("[data-cart-warning]");
if (updateButton && warning) {
    const fields = [...cartForm.querySelectorAll("[data-cart-quantity], [data-cart-note]")];
    const original = new Map(fields.map((input) => [input, input.value]));
    const confirmButton = cartForm.querySelector("[data-cart-confirm]");
    const confirmDialog = document.querySelector("[data-order-confirm]");
    const toast = document.querySelector("[data-cart-toast]");
    let toastTimer;

    const hasChanges = () => fields.some((input) => input.value !== original.get(input));

    const refreshCartWarning = () => {
        const changed = hasChanges();
        updateButton.classList.toggle("is-pending", changed);
        warning.hidden = !changed;
        return changed;
    };

    const showToast = () => {
        if (!toast) return;
        toast.hidden = false;
        toast.classList.add("is-visible");
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => {
            toast.classList.remove("is-visible");
            toast.hidden = true;
        }, 4000);
    };

    fields.forEach((input) => input.addEventListener("input", refreshCartWarning));

    confirmButton?.addEventListener("click", (event) => {
        event.preventDefault();
        if (refreshCartWarning()) {
            showToast();
            return;
        }
        if (confirmDialog && !confirmDialog.open) confirmDialog.showModal();
    });
}

const comanda = document.querySelector("[data-comanda]");
if (comanda) {
    const items = [...comanda.querySelectorAll("[data-comanda-target]")];
    const panels = [...comanda.querySelectorAll("[data-comanda-panel]")];

    items.forEach((item) => {
        item.addEventListener("click", () => {
            items.forEach((button) => {
                const selected = button === item;
                button.classList.toggle("is-selected", selected);
                button.setAttribute("aria-pressed", String(selected));
            });
            panels.forEach((panel) => {
                const selected = panel.dataset.comandaPanel === item.dataset.comandaTarget;
                panel.classList.toggle("is-selected", selected);
                panel.hidden = !selected;
            });
        });
    });

    const list = comanda.querySelector(".comanda-items");
    const hint = comanda.querySelector("[data-comanda-scroll-hint]");
    if (list && hint) {
        const updateHint = () => {
            hint.hidden = list.scrollHeight - list.scrollTop <= list.clientHeight + 4;
        };
        list.addEventListener("scroll", updateHint, { passive: true });
        window.addEventListener("resize", updateHint);
        updateHint();
    }
}

const dateFilter = document.querySelector("[data-date-filter]");
if (dateFilter) {
    const from = dateFilter.querySelector('input[name="desde"]');
    const to = dateFilter.querySelector('input[name="hasta"]');
    const message = dateFilter.querySelector("[data-date-message]");
    const today = from.max;
    const lastValid = new Map([[from, from.value], [to, to.value]]);

    const showMessage = (text) => {
        if (!message) return;
        message.textContent = text;
        message.hidden = false;
        document.body.classList.add("has-date-error");
    };

    const clearMessage = () => {
        if (message) message.hidden = true;
        document.body.classList.remove("has-date-error");
    };

    const submit = () => {
        if (dateFilter.requestSubmit) dateFilter.requestSubmit();
        else dateFilter.submit();
    };

    [from, to].forEach((input) => {
        input.addEventListener("change", () => {
            clearMessage();
            if (!input.value) {
                input.value = lastValid.get(input);
                return;
            }
            if (input.value > today) {
                input.value = lastValid.get(input);
                showMessage("No puedes seleccionar una fecha posterior a hoy.");
                return;
            }
            if (from.value > to.value) {
                input.value = lastValid.get(input);
                showMessage(input === from
                    ? 'La fecha "Desde" no puede ser posterior a "Hasta".'
                    : 'La fecha "Hasta" no puede ser anterior a "Desde".');
                return;
            }
            lastValid.set(input, input.value);
            submit();
        });
    });
}

// Agrega al pedido sin recargar la página, para que el scroll no se mueva.
document.querySelectorAll("form[data-add-to-cart]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const button = form.querySelector("button[type=submit]");
        if (button.disabled) return;
        button.disabled = true;
        try {
            const response = await fetch(form.action, {
                method: "POST",
                body: new FormData(form),
                headers: { "X-Requested-With": "fetch" },
                credentials: "same-origin",
            });
            if (!response.ok || !(response.headers.get("content-type") || "").includes("json")) {
                form.submit();
                return;
            }
            const data = await response.json();
            let box = document.querySelector("[data-toast-box]");
            if (!box) {
                box = document.createElement("div");
                box.className = "toast-box";
                box.dataset.toastBox = "";
                box.setAttribute("aria-live", "polite");
                document.body.appendChild(box);
            }
            const toast = document.createElement("p");
            toast.className = `message ${data.level}`;
            toast.textContent = data.message;
            box.replaceChildren(toast);
            clearTimeout(box.timer);
            box.timer = setTimeout(() => toast.remove(), 3500);
            if (data.added) {
                button.textContent = "Agregado";
                setTimeout(() => { button.textContent = "Agregar"; }, 1200);
            }
        } catch (error) {
            form.submit();
            return;
        }
        button.disabled = false;
    });
});
