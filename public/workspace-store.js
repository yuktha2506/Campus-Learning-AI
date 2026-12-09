const workspace = (() => {
  let accountRequest;
  let databaseRequest;

  function account(refresh = false) {
    if (refresh || !accountRequest) {
      accountRequest = fetch("/api/session", { cache: "no-store" }).then(async (response) => {
        if (!response.ok) return null;
        return (await response.json()).email || null;
      }).catch(() => null);
    }
    return accountRequest;
  }

  function database() {
    if (!databaseRequest) {
      databaseRequest = new Promise((resolve, reject) => {
        const request = indexedDB.open("campus-study-dashboard", 1);
        request.onupgradeneeded = () => {
          const db = request.result;
          for (const name of ["work", "scores"]) {
            db.createObjectStore(name, { keyPath: ["owner", "id"] })
              .createIndex("recent", ["owner", "updatedAt"]);
          }
          db.createObjectStore("planner", { keyPath: "owner" });
        };
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
        request.onblocked = () => reject(new Error("Another tab is blocking dashboard storage."));
      }).catch((error) => {
        databaseRequest = null;
        throw error;
      });
    }
    return databaseRequest;
  }

  async function withStore(name, mode, operation) {
    const db = await database();
    return new Promise((resolve, reject) => {
      const transaction = db.transaction(name, mode);
      const store = transaction.objectStore(name);
      let result;
      transaction.oncomplete = () => resolve(result);
      transaction.onabort = () => reject(transaction.error || new Error("Dashboard storage was interrupted."));
      operation(store, (value) => { result = value; });
    });
  }

  async function read(name, key) {
    return withStore(name, "readonly", (store, setResult) => {
      const request = store.get(key);
      request.onsuccess = () => setResult(request.result);
    });
  }

  async function write(name, row) {
    return withStore(name, "readwrite", (store) => store.put(row));
  }

  function recent(name, owner, limit) {
    return withStore(name, "readonly", (store, setResult) => {
      const rows = [];
      setResult(rows);
      const range = IDBKeyRange.bound([owner, 0], [owner, Number.MAX_SAFE_INTEGER]);
      const request = store.index("recent").openCursor(range, "prev");
      request.onsuccess = () => {
        const cursor = request.result;
        if (!cursor) return;
        rows.push(cursor.value);
        if (rows.length < limit) cursor.continue();
      };
    });
  }

  async function save(kind, title, data, id = crypto.randomUUID()) {
    const owner = await account();
    if (!owner) throw new Error("Sign in to save work to your dashboard.");
    await write("work", { owner, id, kind, title, data, updatedAt: Date.now() });
    return id;
  }

  async function restore(kind) {
    const id = new URLSearchParams(location.search).get("saved");
    if (!id) return null;
    const owner = await account();
    const entry = owner ? await read("work", [owner, id]) : null;
    if (!entry || entry.kind !== kind) throw new Error("This item is unavailable in the current account or browser.");
    return entry;
  }

  async function saveQuizProgress(id, progress) {
    const owner = await account();
    if (!owner || !id) return;
    return withStore("work", "readwrite", (store) => {
      const existing = store.get([owner, id]);
      existing.onsuccess = () => {
        const entry = existing.result;
        if (!entry || entry.kind !== "study") return;
        store.put({ ...entry, updatedAt: Date.now(), data: { ...entry.data, progress } });
      };
    });
  }

  async function recordScore(title, correct, total) {
    const owner = await account();
    if (owner && total) {
      await write("scores", { owner, id: crypto.randomUUID(), title, correct, total, updatedAt: Date.now() });
    }
  }

  async function planner(exam) {
    const owner = await account();
    if (!owner) throw new Error("Sign in to save an exam date.");
    return write("planner", { owner, exam });
  }

  async function snapshot() {
    const owner = await account(true);
    if (!owner) return { owner, work: [], scores: [], exam: null };
    const [work, scores, settings] = await Promise.all([
      recent("work", owner, 8), recent("scores", owner, 4), read("planner", owner),
    ]);
    return { owner, work, scores, exam: settings?.exam || null };
  }

  async function remove(id) {
    const owner = await account();
    if (owner) return withStore("work", "readwrite", (store) => store.delete([owner, id]));
  }

  return { account, save, restore, saveQuizProgress, recordScore, planner, snapshot, remove };
})();


function dashboardSave(kind, button, message) {
  let source;

  button.addEventListener("click", async () => {
    if (!source || button.disabled) return;
    const current = source;
    button.disabled = true;
    message.classList.remove("error");
    message.textContent = "Saving…";
    try {
      const { title, data } = await current.read();
      current.id = await workspace.save(kind, title, data, current.id || undefined);
      if (source === current) {
        button.textContent = "Saved to dashboard";
        message.textContent = "";
      }
    } catch (error) {
      if (source === current) {
        message.classList.add("error");
        message.textContent = error.name === "QuotaExceededError"
          ? "Browser storage is full. Remove an item from your dashboard and try again."
          : current.error || "Could not save this item in your browser. Try again.";
      }
    } finally {
      if (source === current) button.disabled = Boolean(current.id);
    }
  });

  return {
    get id() { return source?.id; },
    show(read, id = null, error = "") {
      const current = { read, id, error };
      source = current;
      message.textContent = "";
      message.classList.remove("error");
      button.textContent = id ? "Saved to dashboard" : "Save to dashboard";
      button.disabled = Boolean(id);
      workspace.account().then((owner) => {
        if (source === current) button.hidden = !owner;
      });
    },
  };
}
