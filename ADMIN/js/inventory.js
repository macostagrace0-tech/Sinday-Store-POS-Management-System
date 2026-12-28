
(() => {
    const API_BASE_URL = "http://localhost:8012";
    const API_PRODUCTS_PATH = "/api/admin/products";
    const form = document.getElementById("editProductForm");
    const dialog = document.getElementById("editProductDialog");
    const productContainer = document.getElementById("inventoryProducts");
    const deletedProductContainer = document.getElementById("deletedProductsList");

    const addButton = document.getElementById("addProductButton");
    const searchInput = document.getElementById("inventorySearch");
    const categoryFilter = document.getElementById("inventoryCategory");
    const emptyMessage = document.getElementById("inventoryEmpty");
    const feedback = document.getElementById("inventoryFeedback");

    const productNameInput = document.getElementById("editProductName");
    const categoryInput = document.getElementById("editProductCategory");
    const priceInput = document.getElementById("editProductPrice");
    const costPriceInput = document.getElementById("editProductCostPrice");
    const stockInput = document.getElementById("editProductStock");
    const unitInput = document.getElementById("editProductUnit");

    const imageInput = document.getElementById("editProductImage");
    const imagePreview = document.getElementById("productImagePreview");
    const previewImage = document.getElementById("previewImage");

    if (!form || !dialog || !productContainer) {
        console.error("Inventory page elements could not be found.");
        return;
    }

    let products = [];
    let deletedProducts = [];
    let categories = [];
    let editingProductId = null;
    let previewObjectUrl = null;
    let previewRequestId = 0;
    let adminRefreshPromise = null;
    const productImageObjectUrls = new Set();

    function showFeedback(message, isError = false) {
        if (!feedback) return;

        feedback.hidden = false;
        feedback.textContent = message;
        feedback.style.color = isError ? "#c0392b" : "#28784e";
    }

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, character => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;"
        })[character]);
    }

    function formatPrice(price) {
        return "₱" + Number(price).toLocaleString("en-PH", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
    }

    function getStockStatus(product) {
        const stock = Number(product.stock_quantity);

        if (stock <= 50) {
            return {
                label: "Low stock",
                className: "lowstock"
            };
        }

        if (stock >= 200) {
            return {
                label: "High",
                className: "highstock"
            };
        }

        return {
            label: "Normal",
            className: "normal"
        };
    }

    function getAdminToken() {
        const token = sessionStorage.getItem("sinday-admin-token");
        return token;
    }

    function refreshAdminAccessToken() {
        if (!adminRefreshPromise) {
            adminRefreshPromise = (async () => {
                const response = await fetch(
                    `${API_BASE_URL}/api/auth/admin/refresh`,
                    {
                        method: "POST",
                        credentials: "include",
                        headers: { "Accept": "application/json" }
                    }
                );
                const result = await response.json();

                if (!response.ok || !result.access_token) {
                    if (response.status === 401) {
                        sessionStorage.removeItem("sinday-admin-token");
                        sessionStorage.removeItem("sinday-admin-user");
                        window.location.href = "login.html";
                    }
                    throw new Error(
                        result.detail || "Admin session expired. Please log in again."
                    );
                }

                sessionStorage.setItem("sinday-admin-token", result.access_token);
                return result.access_token;
            })().finally(() => {
                adminRefreshPromise = null;
            });
        }

        return adminRefreshPromise;
    }

    async function adminApiFetch(path, options = {}) {
        let token = getAdminToken();
        if (!token) token = await refreshAdminAccessToken();

        const send = accessToken => fetch(`${API_BASE_URL}${path}`, {
            ...options,
            credentials: "omit",
            headers: {
                ...(options.headers || {}),
                "Authorization": `Bearer ${accessToken}`
            }
        });

        let response = await send(token);
        if (response.status !== 401) return response;

        const latestToken = getAdminToken();
        if (latestToken && latestToken !== token) {
            response = await send(latestToken);
            if (response.status !== 401) return response;
        }

        return send(await refreshAdminAccessToken());
    }

    async function requestProductsApi(path, method, body) {
        const response = await adminApiFetch(path, {
            method,
            headers: {
                "Accept": "application/json"
            },
            body
        });
        const data = await response.json();

        if (!response.ok || data.success === false) {
            throw new Error(
                data.detail || data.message || "Product request failed."
            );
        }

        return data;
    }

    async function fetchProductImage(productId) {
        const response = await adminApiFetch(
            `${API_PRODUCTS_PATH}/${encodeURIComponent(productId)}/image`,
            {
                headers: { "Accept": "image/jpeg,image/png,image/webp" }
            }
        );

        if (!response.ok) {
            throw new Error(`Product image request failed (${response.status}).`);
        }

        const image = await response.blob();
        if (!image.type.startsWith("image/")) {
            throw new Error("The product image response was not an image.");
        }

        return URL.createObjectURL(image);
    }

    function loadInventoryProductImage(productImage) {
        fetchProductImage(productImage.dataset.productId).then(imageUrl => {
            if (!productImage.isConnected) {
                URL.revokeObjectURL(imageUrl);
                return;
            }

            productImageObjectUrls.add(imageUrl);
            productImage.src = imageUrl;
        }).catch(error => {
            console.error("Product image loading error:", error);
            productImage.dispatchEvent(new Event("error"));
        });
    }

    const productImageObserver = "IntersectionObserver" in window
        ? new IntersectionObserver(entries => {
            entries.forEach(entry => {
                if (!entry.isIntersecting) return;

                productImageObserver.unobserve(entry.target);
                loadInventoryProductImage(entry.target);
            });
        }, {
            root: document.querySelector(".inventory-scroll"),
            rootMargin: "100px"
        })
        : null;

    function clearImagePreview() {
        previewRequestId += 1;

        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
            previewObjectUrl = null;
        }

        if (imagePreview) imagePreview.hidden = true;
        if (previewImage) previewImage.src = "";
    }

    function showImagePreview(imageUrl) {
        if (!imagePreview || !previewImage || !imageUrl) {
            clearImagePreview();
            return;
        }

        previewImage.src = imageUrl;
        imagePreview.hidden = false;
    }

    imageInput?.addEventListener("change", () => {
        const file = imageInput.files[0];

        if (!file) return;

        previewRequestId += 1;

        const allowedTypes = [
            "image/jpeg",
            "image/png",
            "image/webp"
        ];

        if (!allowedTypes.includes(file.type)) {
            imageInput.value = "";
            showFeedback("Please select a JPG, PNG, or WEBP image.", true);
            return;
        }

        if (file.size > 2 * 1024 * 1024) {
            imageInput.value = "";
            showFeedback("Image size must not exceed 2 MB.", true);
            return;
        }

        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
        }

        previewObjectUrl = URL.createObjectURL(file);
        showImagePreview(previewObjectUrl);
    });

    function loadCategories() {
        categoryInput.innerHTML = '<option value="">Select category</option>';
        categoryFilter.innerHTML = '<option value="">All Categories</option>';

        categories.forEach(category => {
            const option = document.createElement("option");
            option.value = category.category_id;
            option.textContent = category.category_name;
            categoryInput.appendChild(option);

            const filterOption = document.createElement("option");
            filterOption.value = category.category_id;
            filterOption.textContent = category.category_name;
            categoryFilter.appendChild(filterOption);
        });

        document.getElementById("totalCategoriesNote").textContent =
            `Across ${categories.length} categories`;

        document.getElementById("inventoryCategoryCount").textContent =
            categories.length;
    }

    function renderProducts() {
        productImageObserver?.disconnect();
        productImageObjectUrls.forEach(URL.revokeObjectURL);
        productImageObjectUrls.clear();

        const search = searchInput.value.toLowerCase().trim();
        const selectedCategory = categoryFilter.value;

        const filteredProducts = products.filter(product => {
            const name = String(product.product_name || "").toLowerCase();
            const code = String(product.product_code || "").toLowerCase();
            const category = String(product.category_name || "").toLowerCase();

            const matchesSearch =
                name.includes(search) ||
                code.includes(search) ||
                category.includes(search);

            const matchesCategory =
                !selectedCategory ||
                String(product.category_id) === selectedCategory;

            return matchesSearch && matchesCategory;
        });

        productContainer.innerHTML = "";

        filteredProducts.forEach(product => {
            const status = getStockStatus(product);
            const hasImage = Boolean(product.product_image);

            const row = document.createElement("div");
            row.className = "inventory-row product-row";
            row.dataset.productId = product.product_id;

            row.innerHTML = `
                <div class="header-product">
                    <div class="inventory-product-identity">
                        <span class="inventory-product-thumbnail ${hasImage ? "has-image" : "no-image"}"
                            role="img"
                            aria-label="${hasImage ? "Product image loading" : "No product image"}">
                            ${hasImage
                                ? `<img data-product-id="${Number(product.product_id)}" alt="${escapeHTML(product.product_name)}" loading="lazy">`
                                : '<i class="fa-regular fa-image" aria-hidden="true"></i>'}
                        </span>
                        <div class="inventory-product-description">
                            <div class="product-name">
                                ${escapeHTML(product.product_name)}
                            </div>
                            <small class="product-code">${escapeHTML(product.product_code)}</small>
                        </div>
                    </div>
                </div>

                <div class="product-category">${escapeHTML(product.category_name)}</div>

                <div class="product-price">
                    ${formatPrice(product.selling_price)}
                </div>

                <div class="product-cost-price">
                    ${formatPrice(product.cost_price)}
                </div>

                <div class="product-stock">
                    ${Number(product.stock_quantity)} ${escapeHTML(product.unit)}
                </div>

                <div class="product-financial-value">
                    ${formatPrice(product.total_cost)}
                </div>

                <div class="product-financial-value">
                    ${formatPrice(product.total_sales)}
                </div>

                <div class="product-financial-value product-potential-profit">
                    ${formatPrice(product.potential_profit)}
                </div>

                <div class="status-cell">
                    <span class="status ${status.className}">
                        ${status.label}
                    </span>
                </div>

                <div class="product-actions">
                    <button type="button" class="menu-button"
                        aria-label="Actions for ${escapeHTML(product.product_name)}"
                        aria-haspopup="true"
                        aria-expanded="false">
                        <i class="fa-solid fa-ellipsis-vertical" aria-hidden="true"></i>
                    </button>
                    <div class="product-menu" role="menu" hidden>
                        <button type="button" role="menuitem" data-action="edit"
                            data-id="${product.product_id}">
                            Edit
                        </button>
                        <button type="button" role="menuitem" data-action="delete"
                            data-id="${product.product_id}">
                            Delete
                        </button>
                    </div>
                </div>
            `;

            const productImage = row.querySelector(".inventory-product-thumbnail img");

            productImage?.addEventListener("error", () => {
                const thumbnail = productImage.parentElement;
                thumbnail.classList.remove("has-image");
                thumbnail.classList.add("no-image");
                thumbnail.setAttribute("aria-label", "Product image unavailable");
                thumbnail.innerHTML =
                    '<i class="fa-regular fa-image" aria-hidden="true"></i>';
            });

            productContainer.appendChild(row);

            if (productImage) {
                if (productImageObserver) {
                    productImageObserver.observe(productImage);
                } else {
                    loadInventoryProductImage(productImage);
                }
            }
        });

        emptyMessage.hidden = filteredProducts.length !== 0;

        document.getElementById("inventoryResultCount").textContent =
            `${filteredProducts.length} products`;

        updateStatistics();
    }

    function renderDeletedProducts() {
        const empty = document.getElementById("deletedProductsEmpty");
        const count = document.getElementById("deletedProductsCount");

        deletedProductContainer.replaceChildren();

        deletedProducts.forEach(product => {
            const row = document.createElement("article");
            row.className = "deleted-product-row";

            row.innerHTML = `
                <div>
                    <strong>${escapeHTML(product.product_name)}</strong>
                    <small>${escapeHTML(product.product_code)} &middot; ${escapeHTML(product.category_name || "Uncategorized")}</small>
                </div>
                <span>${Number(product.stock_quantity)} ${escapeHTML(product.unit)}</span>
                <button type="button" class="restore-product-button"
                    data-action="restore"
                    data-id="${Number(product.product_id)}">Restore</button>`;

            deletedProductContainer.appendChild(row);
        });

        empty.hidden = deletedProducts.length > 0;
        count.textContent = `${deletedProducts.length} deleted`;
    }

    function updateStatistics() {
        document.getElementById("totalProductsCount").textContent =
            products.length;

        const inventoryValue = products.reduce((total, product) => {
            return total + Number(product.total_sales);
        }, 0);

        document.getElementById("inventoryValue").textContent =
            formatPrice(inventoryValue);

        const lowStockCount = products.filter(product => {
            return Number(product.stock_quantity) <= 50;
        }).length;

        document.getElementById("lowStockCount").textContent =
            lowStockCount;
    }

    async function loadInventory() {
        try {
            const data = await requestProductsApi(
                API_PRODUCTS_PATH,
                "GET"
            );

            categories = data.categories || [];
            products = data.products || [];
            deletedProducts = data.deletedProducts || [];

            loadCategories();
            renderProducts();
            renderDeletedProducts();

            console.log("Admin inventory loaded from FastAPI.");
            console.log("Products:", products.length);
            console.log("Categories:", categories.length);
            console.log("Deleted products:", deletedProducts.length);

        } catch (error) {
            console.error("FastAPI inventory loading error:", error);
            showFeedback(error.message, true);
        }
    }

    function closeProductMenus() {
        productContainer.querySelectorAll(".product-menu:not([hidden])").forEach(menu => {
            menu.hidden = true;
            menu.parentElement.querySelector(".menu-button")
                ?.setAttribute("aria-expanded", "false");
        });
    }

    function resetProductForm() {
        form.reset();
        clearImagePreview();

        if (imageInput) imageInput.value = "";
    }

    function openAddDialog() {
        editingProductId = null;
        resetProductForm();

        document.getElementById("editProductTitle").textContent =
            "Add product";

        document.getElementById("productSubmitButton").textContent =
            "Add product";

        dialog.showModal();
    }

    addButton?.addEventListener("click", openAddDialog);

    document.querySelectorAll("[data-close-dialog]").forEach(button => {
        button.addEventListener("click", () => dialog.close());
    });

    form.addEventListener("submit", async event => {
        event.preventDefault();

        const formData = new FormData();

        formData.append("product_name", productNameInput.value.trim());
        formData.append("category_id", categoryInput.value);
        formData.append("selling_price", priceInput.value);
        formData.append("cost_price", costPriceInput.value);
        formData.append("stock_quantity", stockInput.value);
        formData.append("unit", unitInput.value);

        if (imageInput?.files.length > 0) {
            formData.append("product_image", imageInput.files[0]);
        }

        const submitButton = document.getElementById("productSubmitButton");
        submitButton.disabled = true;

        try {
            const result = await requestProductsApi(
                editingProductId
                    ? `${API_PRODUCTS_PATH}/${encodeURIComponent(editingProductId)}`
                    : API_PRODUCTS_PATH,
                editingProductId ? "PUT" : "POST",
                formData
            );

            dialog.close();
            resetProductForm();
            editingProductId = null;

            showFeedback(result.message || "Product saved successfully.");

            await loadInventory();

        } catch (error) {
            showFeedback(error.message, true);

        } finally {
            submitButton.disabled = false;
        }
    });

    productContainer.addEventListener("click", async event => {
        const menuButton = event.target.closest(".menu-button");
        const actionButton = event.target.closest("[data-action]");

        if (menuButton) {
            const menu = menuButton.nextElementSibling;
            const shouldOpen = menu.hidden;

            closeProductMenus();

            if (shouldOpen) {
                const buttonRect = menuButton.getBoundingClientRect();
                menu.hidden = false;
                menu.style.top = `${Math.min(buttonRect.bottom + 4, window.innerHeight - menu.offsetHeight - 8)}px`;
                menu.style.left = `${Math.max(8, buttonRect.right - menu.offsetWidth)}px`;
                menuButton.setAttribute("aria-expanded", "true");
            }

            return;
        }

        if (actionButton?.dataset.action === "edit") {
            const product = products.find(item =>
                String(item.product_id) === actionButton.dataset.id
            );

            if (!product) return;

            closeProductMenus();
            editingProductId = product.product_id;

            resetProductForm();

            productNameInput.value = product.product_name;
            categoryInput.value = product.category_id;
            priceInput.value = product.selling_price;
            costPriceInput.value = product.cost_price;
            stockInput.value = product.stock_quantity;
            unitInput.value = product.unit;

            if (product.product_image) {
                const requestId = previewRequestId;
                fetchProductImage(product.product_id).then(imageUrl => {
                    if (
                        !dialog.open
                        || requestId !== previewRequestId
                        || String(editingProductId) !== String(product.product_id)
                    ) {
                        URL.revokeObjectURL(imageUrl);
                        return;
                    }

                    previewObjectUrl = imageUrl;
                    showImagePreview(imageUrl);
                }).catch(error => {
                    console.error("Product image preview loading error:", error);
                    if (requestId === previewRequestId) {
                        showFeedback("Unable to load the saved product image.", true);
                    }
                });
            }

            document.getElementById("editProductTitle").textContent =
                "Edit product";

            document.getElementById("productSubmitButton").textContent =
                "Save changes";

            dialog.showModal();
        }

        if (actionButton?.dataset.action === "delete") {
            const productId = actionButton.dataset.id;

            closeProductMenus();

            if (!confirm("Are you sure you want to delete this product?")) {
                return;
            }

            try {
                const result = await requestProductsApi(
                    `${API_PRODUCTS_PATH}/${encodeURIComponent(productId)}`,
                    "DELETE"
                );

                showFeedback(result.message || "Product deleted successfully.");

                await loadInventory();

            } catch (error) {
                showFeedback(error.message, true);
            }
        }
    });

    deletedProductContainer.addEventListener("click", async event => {
        const restoreButton = event.target.closest('[data-action="restore"]');

        if (!restoreButton) return;

        restoreButton.disabled = true;

        try {
            const result = await requestProductsApi(
                `${API_PRODUCTS_PATH}/${encodeURIComponent(restoreButton.dataset.id)}/restore`,
                "POST"
            );

            showFeedback(result.message || "Product restored successfully.");

            await loadInventory();

        } catch (error) {
            showFeedback(error.message, true);

        } finally {
            if (restoreButton.isConnected) {
                restoreButton.disabled = false;
            }
        }
    });

    document.addEventListener("click", event => {
        if (!event.target.closest(".product-actions")) {
            closeProductMenus();
        }
    });

    document.addEventListener("keydown", event => {
        if (event.key === "Escape") closeProductMenus();
    });

    searchInput?.addEventListener("input", renderProducts);
    categoryFilter?.addEventListener("change", renderProducts);

    document.addEventListener("inventory-reload", loadInventory);

    loadInventory();
})();
