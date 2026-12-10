const detail = document.querySelector('[data-selected-group]');
if (detail) {
    const region = document.getElementById('tabela-vendas');
    const empty = document.getElementById('vendas-vazias');
    const title = document.getElementById('detalhe');
    const reset = document.getElementById('mostrar-todos');
    const exportLink = document.getElementById('exportar-analitico');
    const links = Array.from(document.querySelectorAll('[data-sales-group]'));
    const compositions = Array.from(detail.querySelectorAll('[data-composition]'));
    const rows = Array.from(region.querySelectorAll('[data-row-group]'));
    const pagination = detail.querySelector('.pagination');
    const previous = pagination.querySelector('[data-page="previous"]');
    const next = pagination.querySelector('[data-page="next"]');
    const status = pagination.querySelector('[data-page="status"]');
    const pageSize = 30;
    let selected = detail.dataset.selectedGroup;
    let matching;
    let pageCount;
    let page;

    function renderPage() {
        const start = (page - 1) * pageSize;
        const end = Math.min(start + pageSize, matching.length);
        rows.forEach(row => { row.hidden = true; });
        matching.slice(start, end).forEach(row => { row.hidden = false; });
        previous.disabled = page === 1;
        next.disabled = page >= pageCount;
        status.textContent = `${start + 1}–${end} de ${matching.length} registros · Página ${page} de ${pageCount}`;
    }

    function selectGroup(group) {
        selected = group;
        page = 1;
        matching = rows.filter(row => !selected || row.dataset.rowGroup === selected);
        pageCount = Math.ceil(matching.length / pageSize);
        const label = links.find(link => link.dataset.salesGroup === selected)?.dataset.groupLabel;
        title.textContent = label ? `Detalhe das vendas · ${label}` : 'Detalhe das vendas';
        reset.hidden = !selected;
        links.forEach(link => {
            if (link === reset) return;
            const active = link.dataset.salesGroup === selected;
            if (active) link.setAttribute('aria-current', 'true');
            else link.removeAttribute('aria-current');
            link.closest('tr').classList.toggle('base', active || !link.dataset.salesGroup);
        });
        compositions.forEach(section => { section.hidden = section.dataset.composition !== selected; });
        const exportUrl = new URL(exportLink.href);
        if (selected) exportUrl.searchParams.set('grupo', selected);
        else exportUrl.searchParams.delete('grupo');
        exportLink.href = exportUrl.href;
        empty.hidden = matching.length > 0;
        region.hidden = !matching.length;
        pagination.hidden = !matching.length;
        renderPage();
    }

    links.forEach(link => link.addEventListener('click', event => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        selectGroup(link.dataset.salesGroup);
        detail.scrollIntoView({ block: 'start' });
    }));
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
    selectGroup(selected);
}