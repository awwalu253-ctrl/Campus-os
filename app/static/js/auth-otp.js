(() => {
  "use strict";

  const container = document.querySelector("[data-otp-input]");
  const hiddenInput = document.getElementById("verification-code");
  const form = document.getElementById("verify-email-form");

  if (!container || !hiddenInput || !form) return;

  const inputs = Array.from(container.querySelectorAll(".otp-input"));
  const length = inputs.length;

  function syncValue() {
    hiddenInput.value = inputs.map(input => input.value).join("");
  }

  function distributeDigits(value, startIndex = 0) {
    const digits = String(value).replace(/[^0-9]/g, "");

    if (!digits) return;

    let position = startIndex;

    for (const digit of digits) {
      if (position >= length) break;
      inputs[position].value = digit;
      position++;
    }

    syncValue();

    const nextIndex = Math.min(position, length - 1);
    inputs[nextIndex].focus();

    if (position >= length) {
      inputs[length - 1].focus();
    }
  }

  inputs.forEach((input, index) => {
    input.addEventListener("input", () => {
      const value = input.value.replace(/[^0-9]/g, "");

      if (value.length > 1) {
        input.value = "";
        distributeDigits(value, index);
        return;
      }

      input.value = value;
      syncValue();

      if (value && index < length - 1) {
        inputs[index + 1].focus();
      }
    });

    input.addEventListener("keydown", event => {
      if (event.key === "Backspace") {
        if (!input.value && index > 0) {
          inputs[index - 1].value = "";
          inputs[index - 1].focus();
          syncValue();
        }
      }

      if (event.key === "ArrowLeft" && index > 0) {
        event.preventDefault();
        inputs[index - 1].focus();
      }

      if (event.key === "ArrowRight" && index < length - 1) {
        event.preventDefault();
        inputs[index + 1].focus();
      }
    });

    input.addEventListener("paste", event => {
      event.preventDefault();
      const pasted = event.clipboardData?.getData("text") || "";
      distributeDigits(pasted, index);
    });
  });

  // Restore previously entered digits if the form returns with an error.
  if (hiddenInput.value) {
    distributeDigits(hiddenInput.value);
  }

  form.addEventListener("submit", () => {
    syncValue();
  });
})();
