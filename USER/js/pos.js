
(() => {
    'use strict';

    /* =========================================================
       INITIAL ELEMENTS
    ========================================================= */

    const store = window.SindayStore;
    const productGrid = document.querySelector('.product-grid');
    const cartBody = document.querySelector('.cart tbody');

    if (!store || !productGrid || !cartBody) {
        console.error('User POS could not initialize. Check SindayStore and POS HTML elements.');
        return;
    }

    const cart = new Map();

    const noProducts = productGrid.querySelector('.no-products');
    const searchInput = document.querySelector('.search input');

    const categoryButtons = [
        ...document.querySelectorAll('.filter[data-category]')
    ];

    const subtotalOutput = document.querySelector(
        '.totals > div:first-child b'
    );

    const totalOutput = document.querySelector(
        '.totals .total b'
    );

    const clearButton = document.querySelector('.cart .clear');
    const completeButton = document.querySelector('.cart .complete');
    const dateSelect = document.querySelector('.cart .date-select');

    if (!subtotalOutput || !totalOutput || !clearButton || !completeButton) {
        console.error('Some required User POS elements are missing.');
        return;
    }

    /* =========================================================
       FALLBACK PRODUCTS
    ========================================================= */

    const fallbackProducts = [
        ...productGrid.querySelectorAll('.pos-product')
    ].map((card, index) => ({
        id: `catalog-${index}`,
        name: card.querySelector('.pname')?.textContent.trim() || 'Product',
        category: card.dataset.category || 'uncategorized',
        categoryLabel: card.querySelector('.meta')?.textContent.trim() || 'Uncategorized',
        price: Number(
            card.querySelector('.price')?.textContent.replace(/[^\d.]/g, '') || 0
        ),
        stock: null,
        unit: ''
    }));

    let products = fallbackProducts;
    let selectedCategory = 'all';

    /* =========================================================
       HELPER FUNCTIONS
    ========================================================= */

    function slugify(value) {
        return String(value || '')
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, '-')
            .replace(/^-|-$/g, '');
    }

    function getProductName(product) {
        return (
            product.name ||
            product.product_name ||
            product.productName ||
            'Unnamed Product'
        );
    }

    function getProductId(product, index) {
        return String(
            product.id ??
            product.product_id ??
            `inventory-${index}`
        );
    }

    function getProductPrice(product) {
        return Number(
            product.price ??
            product.selling_price ??
            0
        ) || 0;
    }

    function getProductStock(product) {
        const stock =
            product.stock ??
            product.stock_quantity;

        if (stock === undefined || stock === null || stock === '') {
            return null;
        }

        return Math.max(0, Number(stock) || 0);
    }

    function getCategoryName(product) {
        const category =
            product.category ||
            product.category_name ||
            product.categoryName;

        if (typeof category === 'object' && category !== null) {
            return category.category_name || category.name || 'Uncategorized';
        }

        return category || 'Uncategorized';
    }

    /* Resolve the relative path saved in products.product_image. */
    function productImagePath(path) {
        if (!path) return '';
        return new URL(
            '../../' + String(path).replace(/^\/+/, ''),
            window.location.href
        ).href;
    }

    function getSavedImage(product) {
        return (
            product.product_image ||
            product.image ||
            ''
        );
    }

    /* =========================================================
       LOAD PRODUCTS
    ========================================================= */

    function loadProducts() {
        try {
            const inventory = store.getInventory();

            if (!Array.isArray(inventory) || inventory.length === 0) {
                products = fallbackProducts;
                return;
            }

            products = inventory.map((product, index) => {
                const name = getProductName(product);
                const categoryName = getCategoryName(product);

                return {
                    ...product,
                    id: getProductId(product, index),
                    name,
                    categoryLabel: categoryName,
                    category: slugify(categoryName),
                    price: getProductPrice(product),
                    stock: getProductStock(product),
                    unit: product.unit || ''
                };
            });

        } catch (error) {
            console.error('Could not load inventory:', error);

            store.makeNotice(
                'Saved inventory could not be loaded. Showing sample products instead.'
            );

            products = fallbackProducts;
        }
    }

    /* =========================================================
       CREATE PRODUCT IMAGE
    ========================================================= */

    function createProductImage(product) {
        const imageContainer = document.createElement('div');

        imageContainer.className = 'pos-product-image-container';

        const fallbackIcon = document.createElement('span');

        fallbackIcon.className = 'pos-product-image-fallback';
        fallbackIcon.setAttribute('aria-hidden', 'true');
        fallbackIcon.style.display = 'flex';

        const icon = document.createElement('i');

        icon.className = 'fa-solid fa-box-open';

        fallbackIcon.append(icon);

        const image = document.createElement('img');

        image.className = 'product-image';
        image.alt = product.name;
        image.loading = 'lazy';

        const imagePath = productImagePath(getSavedImage(product));

        if (imagePath) {
            image.onload = () => {
                image.style.display = 'block';
                fallbackIcon.style.display = 'none';
            };

            image.onerror = () => {
                console.error(
                    `Product image could not be loaded: ${image.src}`
                );

                image.style.display = 'none';
                fallbackIcon.style.display = 'flex';
            };

            image.src = imagePath;

            imageContainer.append(image);
        }

        imageContainer.append(fallbackIcon);

        return imageContainer;
    }

    /* =========================================================
       DISPLAY PRODUCTS
    ========================================================= */

    function renderProducts() {
        const searchTerm = searchInput
            ? searchInput.value.trim().toLowerCase()
            : '';

        const filtered = products.filter((product) => {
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

        productGrid.querySelectorAll('.pos-product').forEach((card) => {
            card.remove();
        });

        filtered.forEach((product) => {
            const card = document.createElement('article');

            card.className = 'card pos-product';
            card.dataset.category = product.category;
            card.dataset.productId = product.id;

            const imageContainer = createProductImage(product);

            const name = document.createElement('div');

            name.className = 'pname';
            name.textContent = product.name;

            const category = document.createElement('div');

            category.className = 'meta';
            category.textContent = product.categoryLabel;

            const price = document.createElement('div');

            price.className = 'price';
            price.textContent = store.formatCurrency(product.price);

            const button = document.createElement('button');

            button.className = 'plus';
            button.type = 'button';
            button.textContent = '+';
            button.setAttribute('aria-label', `Add ${product.name}`);
            button.dataset.addProduct = product.id;

            if (product.stock === 0) {
                button.disabled = true;
                button.title = 'Out of stock';
            }

            card.append(
                imageContainer,
                name,
                category,
                price,
                button
            );

            if (noProducts) {
                productGrid.insertBefore(card, noProducts);
            } else {
                productGrid.append(card);
            }
        });

        if (noProducts) {
            noProducts.hidden = filtered.length > 0;
        }
    }

    /* =========================================================
       DISPLAY CART
    ========================================================= */

    function renderCart() {
        cartBody.replaceChildren();

        let subtotal = 0;

        if (!cart.size) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');

            cell.colSpan = 4;
            cell.textContent = 'Your cart is empty.';
            cell.className = 'cart-empty';

            row.append(cell);
            cartBody.append(row);
        }

        cart.forEach((item) => {
            const lineTotal = item.price * item.quantity;

            subtotal += lineTotal;

            const row = document.createElement('tr');

            const nameCell = document.createElement('td');

            nameCell.textContent = item.name;

            const quantityCell = document.createElement('td');

            const minus = document.createElement('button');

            minus.type = 'button';
            minus.textContent = '−';
            minus.setAttribute(
                'aria-label',
                `Decrease ${item.name} quantity`
            );
            minus.dataset.cartAction = 'decrease';
            minus.dataset.productId = item.id;
            minus.disabled = item.quantity <= 1;

            const quantity = document.createElement('span');

            quantity.textContent = ` ${item.quantity} `;

            const plus = document.createElement('button');

            plus.type = 'button';
            plus.textContent = '+';
            plus.setAttribute(
                'aria-label',
                `Increase ${item.name} quantity`
            );
            plus.dataset.cartAction = 'increase';
            plus.dataset.productId = item.id;

            plus.disabled =
                item.stock !== null &&
                item.quantity >= item.stock;

            quantityCell.append(minus, quantity, plus);

            const priceCell = document.createElement('td');

            priceCell.textContent = store.formatCurrency(item.price);

            const totalCell = document.createElement('td');

            totalCell.textContent = store.formatCurrency(lineTotal);

            row.append(
                nameCell,
                quantityCell,
                priceCell,
                totalCell
            );

            cartBody.append(row);
        });

        subtotalOutput.textContent = store.formatCurrency(subtotal);
        totalOutput.textContent = store.formatCurrency(subtotal);
    }

    /* =========================================================
       ADD PRODUCT TO CART
    ========================================================= */

    function addToCart(productId) {
        const product = products.find(
            (item) => item.id === productId
        );

        if (!product) return;

        const existingItem = cart.get(product.id);

        if (
            product.stock === 0 ||
            (
                existingItem &&
                product.stock !== null &&
                existingItem.quantity >= product.stock
            )
        ) {
            store.makeNotice(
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

    /* =========================================================
       UPDATE CART QUANTITY
    ========================================================= */

    function updateQuantity(productId, change) {
        const item = cart.get(productId);

        if (!item) return;

        const nextQuantity = item.quantity + change;

        if (nextQuantity < 1) return;

        if (
            item.stock !== null &&
            nextQuantity > item.stock
        ) {
            store.makeNotice(
                `Only ${item.stock} ${item.unit || 'units'} of ${item.name} are available.`
            );

            return;
        }

        item.quantity = nextQuantity;

        renderCart();
    }

    /* =========================================================
       REMOVE PRODUCT FROM CART
    ========================================================= */

    function removeFromCart(productId) {
        cart.delete(productId);
        renderCart();
    }

    /* =========================================================
       CALCULATE TOTAL
    ========================================================= */

    function calculateTotal() {
        return [...cart.values()].reduce(
            (sum, item) => sum + item.price * item.quantity,
            0
        );
    }

    /* =========================================================
       CLEAR CART
    ========================================================= */

    function clearCart() {
        cart.clear();
        renderCart();
    }

    /* =========================================================
       UPDATE BROWSER DEMO STOCK
    ========================================================= */

    function saveStockChanges() {
        let inventory;

        try {
            inventory = store.getInventory();
        } catch (error) {
            console.error('Stock could not be read:', error);
            return;
        }

        if (!inventory.length) return;

        const itemsById = new Map(
            [...cart.values()].map((item) => [item.id, item])
        );

        const updatedInventory = inventory.map((product, index) => {
            const id = getProductId(product, index);
            const soldItem = itemsById.get(id);

            if (!soldItem) return product;

            const currentStock = getProductStock(product);

            if (currentStock === null) return product;

            const newStock = Math.max(
                0,
                currentStock - soldItem.quantity
            );

            if (product.stock !== undefined) {
                return {
                    ...product,
                    stock: newStock
                };
            }

            return {
                ...product,
                stock_quantity: newStock
            };
        });

        if (!store.saveInventory(updatedInventory)) {
            store.makeNotice(
                'Inventory stock could not be updated in browser demo storage.'
            );
        }
    }

    /* =========================================================
       COMPLETE PURCHASE
    ========================================================= */

    function completePurchase() {
        if (!cart.size) {
            store.makeNotice(
                'Add at least one product before completing the sale.'
            );

            return;
        }

        const total = calculateTotal();

        const confirmed = window.confirm(
            `Complete this purchase for ${store.formatCurrency(total)}?`
        );

        if (!confirmed) return;

        const transaction = {
            id: `TRX-${Date.now()}`,
            date: new Date().toISOString(),

            cashier:
                document.querySelector('.profile-name')
                    ?.textContent.trim() || 'Cashier',

            items: [...cart.values()].map((item) => ({
                productId: item.id,
                name: item.name,
                category: item.categoryLabel,
                quantity: item.quantity,
                price: item.price,
                subtotal: item.price * item.quantity
            })),

            subtotal: total,
            total,
            source: 'browser-demo',
            databaseSaved: false
        };

        const stored = store.saveTransaction(transaction);

        saveStockChanges();

        window.dispatchEvent(
            new CustomEvent('sinday:transaction-prepared', {
                detail: transaction
            })
        );

        clearCart();

        loadProducts();
        renderProducts();

        store.makeNotice(
            stored
                ? `Purchase prepared for ${store.formatCurrency(total)} in this browser only. No PHP/MySQL data was saved.`
                : 'Purchase was prepared in memory, but browser storage failed. No PHP/MySQL data was saved.'
        );
    }

    /* =========================================================
       CATEGORY FILTERS
    ========================================================= */

    categoryButtons.forEach((button) => {
        button.addEventListener('click', () => {
            selectedCategory = button.dataset.category;

            categoryButtons.forEach((categoryButton) => {
                const isActive = categoryButton === button;

                categoryButton.classList.toggle('active', isActive);

                categoryButton.setAttribute(
                    'aria-pressed',
                    String(isActive)
                );
            });

            renderProducts();
        });
    });

    /* =========================================================
       SEARCH
    ========================================================= */

    if (searchInput) {
        searchInput.addEventListener('input', renderProducts);
    }

    /* =========================================================
       PRODUCT GRID EVENTS
    ========================================================= */

    productGrid.addEventListener('click', (event) => {
        const addButton = event.target.closest('[data-add-product]');

        if (!addButton) return;

        addToCart(addButton.dataset.addProduct);
    });

    /* =========================================================
       CART EVENTS
    ========================================================= */

    cartBody.addEventListener('click', (event) => {
        const button = event.target.closest('[data-cart-action]');

        if (!button) return;

        updateQuantity(
            button.dataset.productId,
            button.dataset.cartAction === 'increase' ? 1 : -1
        );
    });

    /* =========================================================
       CLEAR AND COMPLETE BUTTONS
    ========================================================= */

    clearButton.addEventListener('click', clearCart);
    completeButton.addEventListener('click', completePurchase);

    /* =========================================================
       REFRESH INVENTORY WHEN STORAGE CHANGES
    ========================================================= */

    window.addEventListener('storage', (event) => {
        if (event.key === store.inventoryKey) {
            loadProducts();
            renderProducts();
        }
    });

    /* =========================================================
       INITIALIZE POS
    ========================================================= */

    loadProducts();
    renderProducts();
    renderCart();

    if (dateSelect && dateSelect.options.length > 0) {
        dateSelect.options[0].textContent =
            store.formatDate(new Date());
    }

})();
