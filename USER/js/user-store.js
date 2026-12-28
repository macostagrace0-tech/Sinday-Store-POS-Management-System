(() => {
    const inventoryKey = 'sinday-store-inventory';
    const transactionsKey = 'sinday-store-demo-transactions';
    const currency = new Intl.NumberFormat('en-PH', {
        style: 'currency',
        currency: 'PHP',
        minimumFractionDigits: 2
    });

    function readList(key, label) {
        const saved = window.localStorage.getItem(key);
        if (saved === null) return [];
        const parsed = JSON.parse(saved);
        if (!Array.isArray(parsed)) throw new Error(`Saved ${label} data must be a list.`);
        return parsed;
    }

    function writeList(key, values, label) {
        try {
            window.localStorage.setItem(key, JSON.stringify(values));
            return true;
        } catch (error) {
            console.error(`${label} could not be saved in this browser.`, error);
            return false;
        }
    }

    function makeNotice(message) {
        let notice = document.querySelector('[data-user-notice]');
        if (!notice) {
            notice = document.createElement('p');
            notice.dataset.userNotice = '';
            notice.setAttribute('role', 'status');
            notice.setAttribute('aria-live', 'polite');
            document.body.append(notice);
        }
        notice.textContent = message;
        notice.hidden = false;
        window.clearTimeout(notice.hideTimer);
        notice.hideTimer = window.setTimeout(() => {
            notice.hidden = true;
        }, 4500);
    }

    window.SindayUserStore = {
        inventoryKey,
        transactionsKey,
        getInventory: () => readList(inventoryKey, 'inventory'),
        saveInventory: (products) => writeList(inventoryKey, products, 'Inventory'),
        getTransactions: () => readList(transactionsKey, 'transaction').filter((transaction) =>
            transaction && typeof transaction.id === 'string'
            && typeof transaction.date === 'string'
            && Number.isFinite(Number(transaction.total))
            && Array.isArray(transaction.items)
        ),
        saveTransaction(transaction) {
            try {
                const transactions = readList(transactionsKey, 'transaction');
                transactions.unshift(transaction);
                return writeList(transactionsKey, transactions, 'Transaction');
            } catch (error) {
                console.error('Transaction could not be saved because existing data could not be read.', error);
                return false;
            }
        },
        formatCurrency: (amount) => currency.format(Number(amount) || 0),
        formatDate: (date) => new Intl.DateTimeFormat('en-PH', {
            year: 'numeric',
            month: 'short',
            day: 'numeric'
        }).format(date),
        makeNotice
    };
})();
