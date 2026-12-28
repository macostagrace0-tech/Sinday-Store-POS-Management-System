(() => {
    const inventoryKey = 'sinday-store-inventory';
    const transactionsKey = 'sinday-store-demo-transactions';
    const currency = new Intl.NumberFormat('en-PH', {
        style: 'currency',
        currency: 'PHP',
        minimumFractionDigits: 2
    });

    function readList(key, label) {
        const savedValue = window.localStorage.getItem(key);
        if (savedValue === null) return [];

        const parsedValue = JSON.parse(savedValue);
        if (!Array.isArray(parsedValue)) {
            throw new Error(`Saved ${label} data must be a list.`);
        }
        return parsedValue;
    }

    function writeList(key, values, label) {
        try {
            window.localStorage.setItem(key, JSON.stringify(values));
            return true;
        } catch (error) {
            console.error(`${label} demo data could not be saved in this browser.`, error);
            return false;
        }
    }

    function getInventory() {
        return readList(inventoryKey, 'inventory');
    }

    function saveInventory(products) {
        return writeList(inventoryKey, products, 'Inventory');
    }

    function getTransactions() {
        const transactions = readList(transactionsKey, 'transaction');
        return transactions.filter((transaction) =>
            transaction && typeof transaction.id === 'string'
            && typeof transaction.date === 'string'
            && Number.isFinite(Number(transaction.total))
            && Array.isArray(transaction.items)
        );
    }

    function saveTransaction(transaction) {
        try {
            const transactions = getTransactions();
            transactions.unshift(transaction);
            return writeList(transactionsKey, transactions, 'Transaction');
        } catch (error) {
            console.error('Transaction demo data could not be read before saving.', error);
            return false;
        }
    }

    function formatCurrency(amount) {
        return currency.format(Number(amount) || 0);
    }

    function formatDate(date) {
        return new Intl.DateTimeFormat('en-PH', {
            year: 'numeric',
            month: 'short',
            day: 'numeric'
        }).format(date);
    }

    function makeNotice(message) {
        let notice = document.querySelector('[data-store-notice]');
        if (!notice) {
            notice = document.createElement('p');
            notice.dataset.storeNotice = '';
            notice.setAttribute('role', 'status');
            notice.setAttribute('aria-live', 'polite');
            notice.style.cssText = 'position:fixed;right:1rem;bottom:1rem;z-index:10000;max-width:24rem;padding:.75rem 1rem;border-radius:.5rem;background:#173d2a;color:#fff;box-shadow:0 4px 16px #0003;';
            document.body.append(notice);
        }
        notice.textContent = message;
        notice.hidden = false;
        window.clearTimeout(notice.hideTimer);
        notice.hideTimer = window.setTimeout(() => {
            notice.hidden = true;
        }, 4500);
    }

    window.SindayStore = {
        inventoryKey,
        transactionsKey,
        getInventory,
        saveInventory,
        getTransactions,
        saveTransaction,
        formatCurrency,
        formatDate,
        makeNotice
    };
})();
