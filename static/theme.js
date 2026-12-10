const button = document.getElementById('theme');
const systemTheme = window.matchMedia('(prefers-color-scheme: dark)');
let preference;

try {
    preference = localStorage.getItem('sales-theme');
} catch {
    preference = null;
}
if (preference !== 'dark' && preference !== 'light') preference = null;

function applyTheme() {
    const theme = preference ?? (systemTheme.matches ? 'dark' : 'light');
    document.documentElement.dataset.theme = theme;
    button.setAttribute('aria-label', theme === 'dark' ? 'Ativar tema claro' : 'Ativar tema escuro');
    //button.setAttribute('value', String(theme === 'dark'));
}

applyTheme();
button.hidden = false;
systemTheme.addEventListener('change', applyTheme);

button.addEventListener('click', () => {
    preference = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    applyTheme();
    try {
        localStorage.setItem('sales-theme', preference);
    } catch {
        // The in-page selection still works when storage is unavailable.
    }
});