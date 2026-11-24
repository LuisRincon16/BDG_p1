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
