const form = document.querySelector('#join-form');
const button = form.querySelector('button[type="submit"]');
const invalid = form.querySelector('[aria-invalid="true"]');
if (invalid) invalid.focus();
form.addEventListener('submit', () => {
    button.disabled = true;
    button.textContent = 'Входим…';
});
window.addEventListener('pageshow', () => {
    button.disabled = false;
    button.textContent = 'Войти в лобби';
});
