
let marketplaceToastTimer;

function showMarketplaceToast(message) {
  const toast = document.getElementById("marketplaceToast");

  if (!toast) return;

  toast.textContent = message;
  toast.classList.add("is-visible");

  clearTimeout(marketplaceToastTimer);

  marketplaceToastTimer = setTimeout(() => {
    toast.classList.remove("is-visible");
  }, 3500);
}

document.addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-marketplace-save-form]");

  if (!form) return;

  event.preventDefault();

  const button = form.querySelector("[data-marketplace-save-button]");

  if (!button || button.disabled) return;

  button.disabled = true;
  button.classList.add("is-loading");

  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      credentials: "same-origin",
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json"
      }
    });

    const contentType = response.headers.get("content-type") || "";

    if (!contentType.includes("application/json")) {
      throw new Error(
        response.status === 400
          ? "Invalid request. Refresh the page and try again."
          : "The server returned an unexpected response."
      );
    }

    const data = await response.json();

    if (!response.ok || !data.success) {
      throw new Error(data.message || "Could not update saved listing.");
    }

    const saved = data.saved;

    form.action = saved
      ? form.dataset.unsaveUrl
      : form.dataset.saveUrl;

    button.classList.toggle("is-saved", saved);
    button.setAttribute("aria-pressed", String(saved));
    button.setAttribute(
      "aria-label",
      saved ? "Remove saved item" : "Save item"
    );

    button.innerHTML = saved
      ? `
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M6 3.75A1.75 1.75 0 0 1 7.75 2h8.5A1.75 1.75 0 0 1 18 3.75V22l-6-3.75L6 22V3.75Z" />
        </svg>
        <span>Saved</span>
      `
      : `
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
          stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
          aria-hidden="true">
          <path d="M6 4.75A1.75 1.75 0 0 1 7.75 3h8.5A1.75 1.75 0 0 1 18 4.75V21l-6-3.75L6 21V4.75Z" />
        </svg>
        <span>Save</span>
      `;

  } catch (error) {
    showMarketplaceToast(
      error.message || "Something went wrong. Try again."
    );

  } finally {
    button.disabled = false;
    button.classList.remove("is-loading");
  }
});


document.addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-marketplace-cart-form]");

  if (!form) return;

  event.preventDefault();

  const button = form.querySelector("[data-marketplace-cart-button]");

  if (!button || button.disabled) return;

  const originalContent = button.innerHTML;

  button.disabled = true;
  button.classList.add("is-loading");

  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      credentials: "same-origin",
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json"
      }
    });

    const contentType = response.headers.get("content-type") || "";

    if (!contentType.includes("application/json")) {
      throw new Error(
        response.status === 400
          ? "Invalid request. Refresh and try again."
          : "The server returned an unexpected response."
      );
    }

    const data = await response.json();

    if (!response.ok || !data.success) {
      throw new Error(data.message || "Could not add this product to your cart.");
    }

    // Update every cart badge/link on the page.
    document.querySelectorAll(".marketplace-cart-badge").forEach((badge) => {
      badge.textContent = data.cart_count > 99
        ? "99+"
        : String(data.cart_count);

      badge.hidden = data.cart_count <= 0;
    });

    // Create a badge if the cart was previously empty.
    document.querySelectorAll(".marketplace-cart-link").forEach((link) => {
      let badge = link.querySelector(".marketplace-cart-badge");

      if (data.cart_count > 0 && !badge) {
        badge = document.createElement("span");
        badge.className = "marketplace-cart-badge";
        link.appendChild(badge);
      }

      if (badge) {
        badge.textContent = data.cart_count > 99
          ? "99+"
          : String(data.cart_count);

        badge.hidden = data.cart_count <= 0;
      }
    });

    showMarketplaceToast(data.message || "Added to your cart.");

  } catch (error) {
    showMarketplaceToast(
      error.message || "Something went wrong. Try again."
    );

  } finally {
    button.disabled = false;
    button.classList.remove("is-loading");
    button.innerHTML = originalContent;
  }
});
