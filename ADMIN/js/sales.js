
(() => {
    const store = window.SindayStore;

    const body = document.getElementById('salesTableBody');

    if (!body) return;

    const startInput = document.getElementById('salesStartDate');
    const endInput = document.getElementById('salesEndDate');
    const searchInput = document.getElementById('salesSearch');
    const filterForm = document.getElementById('salesFilters');

    const countOutput = document.getElementById('salesResultCount');
    const emptyState = document.getElementById('salesEmptyState');

    const totalOutput = document.getElementById('salesTotalValue');
    const transactionOutput = document.getElementById('salesTransactionValue');
    const itemsOutput = document.getElementById('salesItemsValue');
    const averageOutput = document.getElementById('salesAverageValue');

    const API_URL = '../../admin_sales.php';
    const DATE_FILTER_STORAGE_KEY = 'sinday-admin-sales-date-range';

    let requestNumber = 0;

    // ------------------------------------------
    // HELPERS
    // ------------------------------------------

    function formatCurrency(value) {
        if (store && typeof store.formatCurrency === 'function') {
            return store.formatCurrency(Number(value) || 0);
        }

        return new Intl.NumberFormat('en-PH', {
            style: 'currency',
            currency: 'PHP'
        }).format(Number(value) || 0);
    }

    function formatDate(value) {
        if (!value) return 'N/A';

        const date = new Date(
            String(value).replace(' ', 'T')
        );

        if (Number.isNaN(date.getTime())) return value;

        return new Intl.DateTimeFormat('en-PH', {
            year: 'numeric',
            month: 'short',
            day: 'numeric'
        }).format(date);
    }

    function makeCell(text, className = '') {
        const cell = document.createElement('td');

        cell.textContent = text ?? '';

        if (className) {
            cell.className = className;
        }

        return cell;
    }

    function showNotice(message) {
        if (store && typeof store.makeNotice === 'function') {
            store.makeNotice(message);
        } else {
            alert(message);
        }
    }

    function formatDateInputValue(date) {
        const year = date.getFullYear();
        const month = String(date.getMonth() + 1).padStart(2, '0');
        const day = String(date.getDate()).padStart(2, '0');

        return `${year}-${month}-${day}`;
    }

    function isDateInputValue(value) {
        return /^\d{4}-\d{2}-\d{2}$/.test(value);
    }

    function initializeDateFilters() {
        const savedRange = localStorage.getItem(DATE_FILTER_STORAGE_KEY);

        if (savedRange) {
            try {
                const { startDate, endDate } = JSON.parse(savedRange);

                if (
                    (startDate === '' || isDateInputValue(startDate)) &&
                    (endDate === '' || isDateInputValue(endDate)) &&
                    (!startDate || !endDate || startDate <= endDate)
                ) {
                    startInput.value = startDate;
                    endInput.value = endDate;
                    return;
                }
            } catch (error) {
                console.warn('Saved sales date filters could not be read.', error);
            }
        }

        const today = new Date();
        startInput.value = formatDateInputValue(
            new Date(today.getFullYear(), today.getMonth(), 1)
        );
        endInput.value = formatDateInputValue(today);
    }

    function saveDateFilters() {
        localStorage.setItem(DATE_FILTER_STORAGE_KEY, JSON.stringify({
            startDate: startInput.value,
            endDate: endInput.value
        }));
    }

    // ------------------------------------------
    // SUMMARY CARDS
    // ------------------------------------------

    function renderSummary(summary) {
        totalOutput.textContent = formatCurrency(
            summary.total_sales
        );

        transactionOutput.textContent = Number(
            summary.total_transactions || 0
        ).toLocaleString('en-PH');

        itemsOutput.textContent = Number(
            summary.items_sold || 0
        ).toLocaleString('en-PH');

        averageOutput.textContent = formatCurrency(
            summary.average_sale
        );
    }

    // ------------------------------------------
    // TRANSACTION TABLE
    // ------------------------------------------

    function renderTransactions(transactions) {
        body.replaceChildren();

        transactions.forEach(transaction => {
            const row = document.createElement('tr');

            row.dataset.date = String(
                transaction.sale_date || ''
            ).slice(0, 10);

            row.dataset.saleId = transaction.sale_id;

            const receiptNumber =
                transaction.receipt_number || transaction.sale_id;

            const status = String(
                transaction.sale_status || 'completed'
            ).toLowerCase();

            const statusLabel =
                status.charAt(0).toUpperCase() + status.slice(1);

            row.append(
                makeCell(
                    formatDate(transaction.sale_date)
                ),

                makeCell(
                    `#${receiptNumber}`,
                    'sales-transaction-id'
                ),

                makeCell(
                    transaction.cashier || 'Unknown'
                ),

                makeCell(
                    Number(transaction.items_sold || 0).toLocaleString('en-PH'),
                    'number-cell'
                ),

                makeCell(
                    formatCurrency(transaction.total_amount),
                    'number-cell sales-total'
                )
            );

            const statusCell = document.createElement('td');

            const statusElement = document.createElement('span');

            statusElement.className = 'sales-status';

            statusElement.textContent = statusLabel;

            statusCell.append(statusElement);

            row.append(statusCell);

            // Details button
            const actionCell = document.createElement('td');

            const detailButton = document.createElement('button');

            detailButton.type = 'button';
            detailButton.className = 'view-details';
            detailButton.textContent = 'Details';

            detailButton.dataset.id = `#${receiptNumber}`;
            detailButton.dataset.date = formatDate(transaction.sale_date);
            detailButton.dataset.cashier = transaction.cashier || 'Unknown';
            detailButton.dataset.items = transaction.items_sold;
            detailButton.dataset.saleId = transaction.sale_id;
            detailButton.dataset.total = formatCurrency(transaction.total_amount);
            detailButton.dataset.payment = transaction.payment_method || 'N/A';
            detailButton.dataset.status = statusLabel;
            detailButton.dataset.lineItems = JSON.stringify(transaction.line_items || []);

            actionCell.append(detailButton);

            row.append(actionCell);

            body.append(row);
        });

        const hasTransactions = transactions.length > 0;

        if (emptyState) {
            emptyState.hidden = hasTransactions;
        }

        if (countOutput) {
            countOutput.textContent =
                `${transactions.length} transaction${transactions.length === 1 ? '' : 's'}`;
        }
    }

    // ------------------------------------------
    // LOAD SALES FROM MYSQL
    // ------------------------------------------

    async function loadSales() {
        const currentRequest = ++requestNumber;

        const params = new URLSearchParams();

        if (startInput.value) {
            params.set('start_date', startInput.value);
        }

        if (endInput.value) {
            params.set('end_date', endInput.value);
        }

        if (searchInput.value.trim()) {
            params.set('search', searchInput.value.trim());
        }

        try {
            const response = await fetch(
                `${API_URL}?${params.toString()}`,
                {
                    method: 'GET',
                    credentials: 'same-origin',
                    headers: {
                        'Accept': 'application/json'
                    }
                }
            );

            const result = await response.json();

            if (currentRequest !== requestNumber) return;

            if (!response.ok || !result.success) {
                throw new Error(
                    result.message || 'Unable to retrieve sales records.'
                );
            }

            renderSummary(result.summary || {});

            renderTransactions(result.transactions || []);

        } catch (error) {
            if (currentRequest !== requestNumber) return;

            console.error('Admin Sales loading error:', error);

            body.replaceChildren();

            if (emptyState) {
                emptyState.hidden = false;
            }

            if (countOutput) {
                countOutput.textContent = '0 transactions';
            }

            renderSummary({
                total_sales: 0,
                total_transactions: 0,
                items_sold: 0,
                average_sale: 0
            });

            showNotice(error.message);
        }
    }

    // ------------------------------------------
    // DATE FILTER VALIDATION
    // ------------------------------------------

    function validateDates() {
        endInput.setCustomValidity('');

        if (
            startInput.value &&
            endInput.value &&
            startInput.value > endInput.value
        ) {
            endInput.setCustomValidity(
                'End date must be the same as or later than the start date.'
            );

            endInput.reportValidity();

            return false;
        }

        return true;
    }

    // ------------------------------------------
    // FILTER EVENTS
    // ------------------------------------------

    if (filterForm) {
        filterForm.addEventListener('submit', event => {
            event.preventDefault();

            if (!validateDates()) return;

            saveDateFilters();
            loadSales();
        });
    }

    startInput.addEventListener('change', () => {
        if (validateDates()) {
            saveDateFilters();
            loadSales();
        }
    });

    endInput.addEventListener('change', () => {
        if (validateDates()) {
            saveDateFilters();
            loadSales();
        }
    });

    searchInput.addEventListener('input', () => {
        loadSales();
    });

    // ------------------------------------------
    // INITIALIZE
    // ------------------------------------------

    initializeDateFilters();
    loadSales();

})();
