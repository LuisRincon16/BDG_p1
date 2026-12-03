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
