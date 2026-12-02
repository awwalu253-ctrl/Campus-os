"use strict";

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.target);
      if (!input) return;

      const reveal = input.type === "password";
      input.type = reveal ? "text" : "password";
      button.textContent = reveal ? "Hide" : "Show";
      button.setAttribute("aria-pressed", String(reveal));
      button.setAttribute(
        "aria-label",
        reveal ? "Hide password" : "Show password"
      );
    });
  });

  document.querySelectorAll("[data-password-strength]").forEach((meter) => {
    const input = document.getElementById(meter.dataset.target);
    const bar = meter.querySelector("[data-strength-bar]");
    const label = meter.querySelector("[data-strength-label]");

    if (!input || !bar || !label) return;

    input.addEventListener("input", () => {
      const value = input.value;
      let score = 0;

      if (value.length >= 10) score++;
      if (value.length >= 14) score++;
      if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score++;
      if (/\d/.test(value)) score++;
      if (/[^A-Za-z0-9]/.test(value)) score++;

      const levels = [
        { width: "0%", text: "Enter a password to check its strength." },
        { width: "20%", text: "Very weak" },
        { width: "40%", text: "Weak" },
        { width: "60%", text: "Fair" },
        { width: "80%", text: "Good" },
        { width: "100%", text: "Strong" },
      ];

      const level = value.length === 0
        ? levels[0]
        : levels[Math.max(1, score)];

      bar.style.width = level.width;
      label.textContent = level.text;
      meter.dataset.level = value.length === 0 ? "empty" : String(score);
    });
  });
});
