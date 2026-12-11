(function () {
  const csrfTokenMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfTokenMeta ? csrfTokenMeta.getAttribute("content") : "";

  // 1. Offline connectivity notice for sensitive operations
  const offlineBanner = document.getElementById("offline-warning-banner");
  function syncOnlineStatus() {
    if (!offlineBanner) return;
    offlineBanner.classList.toggle("d-none", navigator.onLine);
  }
  window.addEventListener("online", syncOnlineStatus);
  window.addEventListener("offline", syncOnlineStatus);
  syncOnlineStatus();

  // 2. Register PWA Service Worker & Chrome Install Prompt
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/service-worker.js").catch(() => {});
  }

  let deferredInstallPrompt = null;
  const installBtn = document.getElementById("pwa-install-btn");
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    if (installBtn) {
      installBtn.classList.remove("d-none");
    }
  });

  if (installBtn) {
    installBtn.addEventListener("click", async () => {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      await deferredInstallPrompt.userChoice;
      deferredInstallPrompt = null;
      installBtn.classList.add("d-none");
    });
  }

  // 3. Loading indicator on form submissions
  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", () => {
      const btn = form.querySelector('button[type="submit"]');
      if (btn && !btn.dataset.noSpinner) {
        btn.disabled = true;
        const original = btn.innerHTML;
        btn.dataset.originalHtml = original;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Processing...';
        setTimeout(() => {
          btn.disabled = false;
          if (btn.dataset.originalHtml) btn.innerHTML = btn.dataset.originalHtml;
        }, 6000);
      }
    });
  });

  // 4. Poll unread notifications when logged in
  const notifBadge = document.getElementById("nav-notif-badge");
  const notifList = document.getElementById("nav-notif-list");
  async function pollNotifications() {
    if (!notifBadge || !navigator.onLine) return;
    try {
      const res = await fetch("/api/notifications");
      if (!res.ok) return;
      const data = await res.json();
      notifBadge.textContent = data.unread_count;
      notifBadge.classList.toggle("d-none", data.unread_count === 0);
      if (notifList && Array.isArray(data.notifications)) {
        if (data.notifications.length === 0) {
          notifList.innerHTML = '<div class="p-3 text-muted small">No notifications yet.</div>';
        } else {
          notifList.innerHTML = data.notifications
            .slice(0, 6)
            .map(
              (n) => `
              <div class="dropdown-item text-wrap border-bottom py-2 ${n.is_read ? "" : "bg-light"}">
                <div class="fw-semibold small">${escapeHtml(n.title)}</div>
                <div class="small text-muted">${escapeHtml(n.message)}</div>
                <div class="text-primary" style="font-size:0.72rem;">${escapeHtml(n.created_at)}</div>
              </div>`
            )
            .join("");
        }
      }
    } catch (_) {}
  }
  if (notifBadge) {
    setInterval(pollNotifications, 25000);
  }

  // 5. AI Hospital Assistant Widget
  const aiToggle = document.getElementById("ai-widget-toggle");
  const aiPanel = document.getElementById("ai-chat-panel");
  const aiClose = document.getElementById("ai-widget-close");
  const aiForm = document.getElementById("ai-chat-form");
  const aiInput = document.getElementById("ai-chat-input");
  const aiMessages = document.getElementById("ai-chat-messages");

  if (aiToggle && aiPanel) {
    aiToggle.addEventListener("click", () => {
      aiPanel.style.display = aiPanel.style.display === "block" ? "none" : "block";
    });
  }
  if (aiClose && aiPanel) {
    aiClose.addEventListener("click", () => {
      aiPanel.style.display = "none";
    });
  }
  if (aiForm && aiInput && aiMessages) {
    aiForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = aiInput.value.trim();
      if (!text) return;
      aiMessages.innerHTML += `<div class="mb-2 text-end"><span class="badge bg-primary text-wrap p-2">${escapeHtml(text)}</span></div>`;
      aiInput.value = "";
      aiMessages.scrollTop = aiMessages.scrollHeight;

      try {
        const res = await fetch("/api/ai/assistant", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({ message: text }),
        });
        const data = await res.json();
        let docsHtml = "";
        if (data.recommended_doctors && data.recommended_doctors.length > 0) {
          docsHtml =
            '<ul class="mt-2 mb-1 ps-3">' +
            data.recommended_doctors
              .map(
                (d) =>
                  `<li><a href="/appointments/book/${d.id}">${escapeHtml(d.name)}</a> (${escapeHtml(d.working_days)}) - ${d.available_slots_today} open today</li>`
              )
              .join("") +
            "</ul>";
        }
        aiMessages.innerHTML += `
          <div class="mb-2 p-2 rounded bg-light border">
            <div>${escapeHtml(data.reply)}</div>
            ${docsHtml}
            <div class="text-muted mt-1" style="font-size:0.72rem;">${escapeHtml(data.disclaimer)}</div>
          </div>`;
        aiMessages.scrollTop = aiMessages.scrollHeight;
      } catch (_) {
        aiMessages.innerHTML += '<div class="text-danger small">Unable to reach assistant right now.</div>';
      }
    });
  }

  function escapeHtml(str) {
    return String(str || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }
})();
