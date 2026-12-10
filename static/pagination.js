const table = document.querySelector('#tabela-vendas table');
const pagination = document.querySelector('.pagination');

if (table && pagination) {
    const rows = Array.from(table.tBodies[0].rows);
    const previous = pagination.querySelector('[data-page="previous"]');
    const next = pagination.querySelector('[data-page="next"]');
    const status = pagination.querySelector('[data-page="status"]');
    const pageSize = 30;
    const pageCount = Math.ceil(rows.length / pageSize);
    let page = 1;

    function renderPage() {
        const start = (page - 1) * pageSize;
        const end = Math.min(start + pageSize, rows.length);
        rows.forEach((row, index) => {
            row.hidden = index < start || index >= end;
        });
        previous.disabled = page === 1;
        next.disabled = page === pageCount;
        status.textContent = `${start + 1}–${end} de ${rows.length} registros · Página ${page} de ${pageCount}`;
    }

    previous.addEventListener('click', () => {
        if (page > 1) {
            page -= 1;
            renderPage();
        }
    });
    next.addEventListener('click', () => {
        if (page < pageCount) {
            page += 1;
            renderPage();
        }
    });
    renderPage();
    pagination.hidden = false;
}