
(() => {
    const store = window.SindayStore;

    const productGrid = document.querySelector('.product-grid');
    const cartBody = document.querySelector('.cart tbody');

    if (!productGrid || !cartBody) return;

    const cart = new Map();

    const noProducts = productGrid.querySelector('.no-products');
    const searchInput = document.querySelector('.search input');
    const categoryButtons = [
        ...document.querySelectorAll('.filter[data-category]')
    ];

    const subtotalOutput = document.querySelector(
        '.cart-totals > div:first-child strong'
    );

    const discountOutput = document.querySelector(
        '.cart-totals > div:nth-child(2) strong'
    );

    const totalOutput = document.querySelector(
        '.cart-grand-total strong'
    );

    const cartCount = document.querySelector('.cart .result-count');
    const saleDate = document.querySelector('.cart .sale-date');

    const clearButton = document.querySelector('.cart .clear');
    const completeButton = document.querySelector('.cart .complete');

    const amountPaidInput = document.getElementById('amountPaid');
    const changeAmountOutput = document.getElementById('changeAmount');

    const receiptDialog = document.getElementById('saleReceiptDialog');

    let products = [];
    let selectedCategory = 'all';

    const INVENTORY_URL = '../../admin_inventory.php';
    const CHECKOUT_URL = '../../admin_checkout.php';

    // --------------------------------------------------
    // HELPER FUNCTIONS
    // --------------------------------------------------

    function formatCurrency(value) {
        if (store && typeof store.formatCurrency === 'function') {
            return store.formatCurrency(Number(value) || 0);
        }

        return new Intl.NumberFormat('en-PH', {
            style: 'currency',
            currency: 'PHP'
        }).format(Number(value) || 0);
    }

    function showNotice(message) {
        if (store && typeof store.makeNotice === 'function') {
            store.makeNotice(message);
        } else {
            alert(message);
        }
    }

    function slugify(value) {
        return String(value || 'uncategorized')
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, '-')
            .replace(/^-|-$/g, '');
    }

    function getStockStatus(stock) {
        const quantity = Number(stock) || 0;

        if (quantity <= 50) {
            return { label: 'Low stock', className: 'lowstock' };
        }

        if (quantity >= 200) {
            return { label: 'High', className: 'highstock' };
        }

        return { label: 'Normal', className: 'normal' };
    }

    function escapeHTML(value) {
        return String(value ?? '').replace(/[&<>"']/g, character => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#039;'
        })[character]);
    }

    function getProductImageUrl(imagePath) {
        if (!imagePath) return '';
        return new URL(
            '../../' + String(imagePath).replace(/^\/+/, ''),
            window.location.href
        ).href;
    }

    // --------------------------------------------------
    // LOAD PRODUCTS FROM MYSQL
    // --------------------------------------------------

    async function loadProducts() {
        productGrid.querySelectorAll('.pos-product').forEach(card => {
            card.remove();
        });

        noProducts.hidden = false;
        noProducts.textContent = 'Loading products...';

        try {
            const response = await fetch(INVENTORY_URL, {
                method: 'GET',
                credentials: 'same-origin',
                cache: 'no-store',
                headers: {
                    'Accept': 'application/json'
                }
            });

            const result = await response.json();

            if (!response.ok || !result.success) {
                throw new Error(
                    result.message || 'Unable to load inventory.'
                );
            }

            products = (result.products || []).map(product => ({
                id: String(product.product_id),
                productId: Number(product.product_id),
                name: product.product_name,
                categoryLabel: product.category_name || 'Uncategorized',
                category: slugify(product.category_name),
                price: Number(product.selling_price),
                stock: Number(product.stock_quantity),
                unit: product.unit || 'units',
                image: product.product_image || ''
            }));

            renderProducts();

        } catch (error) {
            console.error('Admin inventory loading error:', error);

            products = [];

            noProducts.hidden = false;
            noProducts.textContent = error.message;

            showNotice(
                'Unable to load products from the database. Please check your Admin login and PHP connection.'
            );
        }
    }

    // --------------------------------------------------
    // DISPLAY PRODUCTS
    // --------------------------------------------------

    function renderProducts() {
        const searchTerm = searchInput.value.trim().toLowerCase();

        const filteredProducts = products.filter(product => {
            const matchesCategory =
                selectedCategory === 'all' ||
                product.category === selectedCategory;

            const matchesSearch =
                !searchTerm ||
                `${product.name} ${product.categoryLabel}`
                    .toLowerCase()
                    .includes(searchTerm);

            return matchesCategory && matchesSearch;
        });

        productGrid.querySelectorAll('.pos-product').forEach(card => {
            card.remove();
        });

        filteredProducts.forEach(product => {
            const card = document.createElement('article');

            card.className = 'card pos-product';
            card.dataset.category = product.category;
            card.dataset.productId = product.id;

            const imagePath = getProductImageUrl(product.image);

            if (imagePath) {
                const image = document.createElement('img');

                image.src = imagePath;
                image.alt = product.name;

                image.addEventListener('load', () => {
                    card.classList.add('has-image');
                }, { once: true });

                image.addEventListener('error', () => {
                    image.remove();
                    card.classList.remove('has-image');
                }, { once: true });

                card.append(image);
            }

            const name = document.createElement('div');
            name.className = 'pname';
            name.textContent = product.name;

            const category = document.createElement('div');
            category.className = 'meta';
            category.textContent = product.categoryLabel;

            const stockStatus = getStockStatus(product.stock);
            const status = document.createElement('span');
            status.className = `stock-status ${stockStatus.className}`;
            status.textContent = stockStatus.label;
            status.setAttribute(
                'aria-label',
                `Stock status: ${stockStatus.label}`
            );

            const stock = document.createElement('div');
            stock.className = 'stock';
            stock.textContent =
                `${product.stock} ${product.unit} available`;

            const price = document.createElement('div');
            price.className = 'price';
            price.textContent = formatCurrency(product.price);

            const button = document.createElement('button');

            button.className = 'plus';
            button.type = 'button';
            button.dataset.addProduct = product.id;

            button.textContent = '+';

            button.disabled = product.stock <= 0;

            button.setAttribute(
                'aria-label',
                product.stock > 0
                    ? `Add ${product.name} to sale`
                    : `${product.name} is out of stock`
            );

            if (button.disabled) {
                button.title = `${product.name} is out of stock`;
            }

            const footer = document.createElement('div');
            footer.className = 'pos-product-footer';
            footer.append(price, button);

            card.append(name, category, status, stock, footer);

            productGrid.insertBefore(card, noProducts);
        });

        noProducts.hidden = filteredProducts.length > 0;

        if (filteredProducts.length === 0) {
            noProducts.textContent = products.length
                ? 'No products found.'
                : 'No active products in inventory.';
        }
    }

    // --------------------------------------------------
    // CART
    // --------------------------------------------------

    function calculateTotal() {
        return [...cart.values()].reduce(
            (sum, item) => sum + item.price * item.quantity,
            0
        );
    }

    function renderCart() {
        cartBody.replaceChildren();

        let subtotal = 0;
        let itemCount = 0;

        cart.forEach(item => {
            const lineTotal = item.price * item.quantity;

            subtotal += lineTotal;
            itemCount += item.quantity;

            const row = document.createElement('tr');

            const nameCell = document.createElement('td');

            const itemName = document.createElement('span');
            itemName.className = 'cart-item-name';
            itemName.textContent = item.name;

            const removeButton = document.createElement('button');

            removeButton.type = 'button';
            removeButton.className = 'cart-remove';
            removeButton.textContent = '×';
            removeButton.dataset.removeProduct = item.id;

            removeButton.setAttribute(
                'aria-label',
                `Remove ${item.name} from sale`
            );

            nameCell.append(itemName, removeButton);

            const quantityCell = document.createElement('td');

            const minusButton = document.createElement('button');

            minusButton.type = 'button';
            minusButton.textContent = '−';
            minusButton.dataset.cartAction = 'decrease';
            minusButton.dataset.productId = item.id;
            minusButton.disabled = item.quantity <= 1;

            const quantity = document.createElement('span');
            quantity.textContent = ` ${item.quantity} `;

            const plusButton = document.createElement('button');

            plusButton.type = 'button';
            plusButton.textContent = '+';
            plusButton.dataset.cartAction = 'increase';
            plusButton.dataset.productId = item.id;

            plusButton.disabled = item.quantity >= item.stock;

            quantityCell.append(
                minusButton,
                quantity,
                plusButton
            );

            const priceCell = document.createElement('td');
            priceCell.textContent = formatCurrency(item.price);

            const totalCell = document.createElement('td');
            totalCell.textContent = formatCurrency(lineTotal);

            row.append(
                nameCell,
                quantityCell,
                priceCell,
                totalCell
            );

            cartBody.append(row);
        });

        if (cart.size === 0) {
            const row = document.createElement('tr');

            const emptyCell = document.createElement('td');

            emptyCell.className = 'cart-empty';
            emptyCell.colSpan = 4;
            emptyCell.textContent = 'Add a product to begin.';

            row.append(emptyCell);
            cartBody.append(row);
        }

        subtotalOutput.textContent = formatCurrency(subtotal);
        discountOutput.textContent = formatCurrency(0);
        totalOutput.textContent = formatCurrency(subtotal);

        cartCount.textContent =
            `${itemCount} item${itemCount === 1 ? '' : 's'}`;

        updateChange();
    }

    function updateChange() {
        const amountPaid = Number(amountPaidInput.value);

        const change =
            amountPaidInput.value.trim() !== '' &&
            Number.isFinite(amountPaid)
                ? Math.max(
                    0,
                    Math.round(
                        (amountPaid - calculateTotal()) * 100
                    ) / 100
                )
                : 0;

        changeAmountOutput.textContent = formatCurrency(change);
    }

    function addToCart(productId) {
        const product = products.find(
            item => item.id === productId
        );

        if (!product) return;

        const existingItem = cart.get(product.id);

        if (
            product.stock <= 0 ||
            (
                existingItem &&
                existingItem.quantity >= product.stock
            )
        ) {
            showNotice(
                `${product.name} does not have enough stock.`
            );

            return;
        }

        cart.set(product.id, {
            ...product,
            quantity: existingItem
                ? existingItem.quantity + 1
                : 1
        });

        renderCart();
    }

    function updateQuantity(productId, change) {
        const item = cart.get(productId);

        if (!item) return;

        const nextQuantity = item.quantity + change;

        if (nextQuantity < 1) return;

        if (nextQuantity > item.stock) {
            showNotice(
                `Only ${item.stock} ${item.unit} of ${item.name} are available.`
            );

            return;
        }

        item.quantity = nextQuantity;

        renderCart();
    }

    function removeFromCart(productId) {
        cart.delete(productId);
        renderCart();
    }

    function clearCart() {
        cart.clear();

        amountPaidInput.value = '';

        renderCart();
    }

    // --------------------------------------------------
    // RECEIPT
    // --------------------------------------------------

    function showSaleReceipt(sale) {
        const saleDateValue = sale.date || sale.created_at || new Date();

        const date = new Date(saleDateValue);

        document.getElementById('saleReceiptDate').textContent =
            new Intl.DateTimeFormat('en-PH', {
                year: 'numeric',
                month: 'short',
                day: 'numeric',
                hour: 'numeric',
                minute: '2-digit'
            }).format(date);

        document.getElementById('saleReceiptCashier').textContent =
            sale.cashier || sale.full_name || 'Admin';

        document.getElementById('saleReceiptId').textContent =
            sale.receipt_number || sale.sale_id || 'N/A';

        document.getElementById('saleReceiptSubtotal').textContent =
            formatCurrency(sale.subtotal);

        document.getElementById('saleReceiptDiscount').textContent =
            formatCurrency(sale.discount || 0);

        document.getElementById('saleReceiptTotal').textContent =
            formatCurrency(
                sale.total_amount ?? sale.total
            );

        document.getElementById('saleReceiptCashReceived').textContent =
            formatCurrency(sale.amount_paid);

        document.getElementById('saleReceiptChange').textContent =
            formatCurrency(sale.change_amount ?? sale.changeAmount);

        const receiptItems = document.getElementById(
            'saleReceiptItems'
        );

        receiptItems.replaceChildren();

        (sale.items || []).forEach(item => {
            const row = document.createElement('tr');

            const values = [
                item.name || item.product_name,
                item.quantity,
                formatCurrency(item.price ?? item.unit_price),
                formatCurrency(
                    item.subtotal ?? item.line_total
                )
            ];

            values.forEach(value => {
                const cell = document.createElement('td');
                cell.textContent = value ?? '';
                row.append(cell);
            });

            receiptItems.append(row);
        });

        receiptDialog.showModal();
    }

    // --------------------------------------------------
    // COMPLETE SALE - SAVE TO MYSQL
    // --------------------------------------------------

    async function completePurchase() {
        if (cart.size === 0) {
            showNotice(
                'Add at least one product before completing the sale.'
            );

            return;
        }

        const total = calculateTotal();
        const amountPaid = Number(amountPaidInput.value);

        if (
            amountPaidInput.value.trim() === '' ||
            !Number.isFinite(amountPaid) ||
            amountPaid < total
        ) {
            showNotice(
                'Enter cash received that is equal to or greater than the sale total.'
            );

            amountPaidInput.focus();
            return;
        }

        const items = [...cart.values()].map(item => ({
            product_id: item.productId,
            quantity: item.quantity
        }));

        const confirmed = window.confirm(
            `Complete this purchase for ${formatCurrency(total)}?`
        );

        if (!confirmed) return;

        completeButton.disabled = true;
        completeButton.textContent = 'Processing...';

        try {
            const response = await fetch(CHECKOUT_URL, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json'
                },
                body: JSON.stringify({
                    items: items,
                    amount_paid: amountPaid
                })
            });

            const result = await response.json();

            if (!response.ok || !result.success) {
                throw new Error(
                    result.message || 'Unable to complete the sale.'
                );
            }

            const sale = result.sale || result;

            // Clear the cart only after the server confirms success.
            clearCart();

            // Reload the actual database stock.
            await loadProducts();

            // Display the receipt returned by PHP.
            showSaleReceipt(sale);

            showNotice(
                'Sale successfully saved to the database.'
            );

        } catch (error) {
            console.error('Admin checkout error:', error);

            showNotice(error.message);

        } finally {
            completeButton.disabled = false;
            completeButton.textContent = 'Complete sale';
        }
    }

    // --------------------------------------------------
    // CATEGORY FILTERS
    // --------------------------------------------------

    categoryButtons.forEach(button => {
        button.addEventListener('click', () => {
            selectedCategory = button.dataset.category;

            categoryButtons.forEach(categoryButton => {
                const isActive = categoryButton === button;

                categoryButton.classList.toggle(
                    'active',
                    isActive
                );

                categoryButton.setAttribute(
                    'aria-pressed',
                    String(isActive)
                );
            });

            renderProducts();
        });
    });

    searchInput.addEventListener('input', renderProducts);

    // --------------------------------------------------
    // PRODUCT EVENTS
    // --------------------------------------------------

    productGrid.addEventListener('click', event => {
        const addButton = event.target.closest(
            '[data-add-product]'
        );

        if (!addButton) return;

        addToCart(addButton.dataset.addProduct);
    });

    // --------------------------------------------------
    // CART EVENTS
    // --------------------------------------------------

    cartBody.addEventListener('click', event => {
        const removeButton = event.target.closest(
            '[data-remove-product]'
        );

        if (removeButton) {
            removeFromCart(
                removeButton.dataset.removeProduct
            );

            return;
        }

        const actionButton = event.target.closest(
            '[data-cart-action]'
        );

        if (!actionButton) return;

        updateQuantity(
            actionButton.dataset.productId,
            actionButton.dataset.cartAction === 'increase' ? 1 : -1
        );
    });

    // --------------------------------------------------
    // BUTTON EVENTS
    // --------------------------------------------------

    clearButton.addEventListener('click', clearCart);

    completeButton.addEventListener(
        'click',
        completePurchase
    );

    amountPaidInput.addEventListener(
        'input',
        updateChange
    );

    document.getElementById('closeSaleReceipt')
        .addEventListener('click', () => {
            receiptDialog.close();
        });

    document.getElementById('printSaleReceipt')
        .addEventListener('click', () => {
            window.print();
        });

    // --------------------------------------------------
    // INITIALIZE POS
    // --------------------------------------------------

    if (store && typeof store.formatDate === 'function') {
        saleDate.textContent = store.formatDate(new Date());
    } else {
        saleDate.textContent = new Date().toLocaleDateString('en-PH');
    }

    renderCart();
    loadProducts();

    // Keep open POS screens in sync with inventory and stock changes from either role.
    window.setInterval(() => {
        if (!document.hidden) loadProducts();
    }, 15000);
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) loadProducts();
    });

})();
