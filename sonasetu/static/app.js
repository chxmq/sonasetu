// The only script: a Print button on challans. Kept in a file so the Content-Security-Policy can forbid inline scripts.
document.querySelectorAll("[data-print]").forEach((button) => button.addEventListener("click", () => window.print()));
