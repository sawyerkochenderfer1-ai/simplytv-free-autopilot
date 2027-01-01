const databases = new Map();

export function getStore(name) {
  if (!databases.has(name)) databases.set(name, new Map());
  const entries = databases.get(name);
  return {
    async list({ prefix = "" } = {}) {
      return { blobs: [...entries.keys()].filter((key) => key.startsWith(prefix)).map((key) => ({ key })) };
    },
    async get(key, options = {}) {
      const value = entries.get(key);
      if (value === undefined) return null;
      return options.type === "json" ? structuredClone(value) : JSON.stringify(value);
    },
    async setJSON(key, value) {
      entries.set(key, structuredClone(value));
    },
    async delete(key) {
      entries.delete(key);
    },
  };
}
