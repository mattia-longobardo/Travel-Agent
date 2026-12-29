import { listChats, createChat, getMessages, listChatGroups, setChatStatus, shareChat, adminListUsers, adminUsersCsvUrl } from "@/lib/api";

function mockFetch(status: number, body: unknown) {
  return vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  });
}

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

test("listChats GETs /api/chats and returns array", async () => {
  const f = mockFetch(200, [{ id: 1, title: "A", params_json: {}, owner_id: 1, permission: "owner" }]);
  vi.stubGlobal("fetch", f);
  const res = await listChats();
  expect(f).toHaveBeenCalledWith("/api/chats", expect.objectContaining({ credentials: "include" }));
  expect(res[0].id).toBe(1);
});

test("createChat POSTs title to /api/chats", async () => {
  const f = mockFetch(201, { id: 5, title: "Nuova chat", params_json: {}, owner_id: 1, permission: "owner" });
  vi.stubGlobal("fetch", f);
  const res = await createChat("Nuova chat");
  const [url, opts] = f.mock.calls[0];
  expect(url).toBe("/api/chats");
  expect(opts.method).toBe("POST");
  expect(JSON.parse(opts.body)).toEqual({ title: "Nuova chat" });
  expect(res.id).toBe(5);
});

test("getMessages GETs the messages collection", async () => {
  const f = mockFetch(200, []);
  vi.stubGlobal("fetch", f);
  await getMessages(7);
  expect(f).toHaveBeenCalledWith("/api/chats/7/messages", expect.objectContaining({ credentials: "include" }));
});

test("listChatGroups GETs /api/chat-groups", async () => {
  const f = mockFetch(200, []);
  vi.stubGlobal("fetch", f);
  await listChatGroups();
  expect(f).toHaveBeenCalledWith("/api/chat-groups", expect.objectContaining({ credentials: "include" }));
});

test("setChatStatus PATCHes status", async () => {
  const f = mockFetch(200, {});
  vi.stubGlobal("fetch", f);
  await setChatStatus(3, "archived");
  const [url, opts] = f.mock.calls[0];
  expect(url).toBe("/api/chats/3"); expect(opts.method).toBe("PATCH");
  expect(JSON.parse(opts.body)).toEqual({ status: "archived" });
});

test("shareChat POSTs email + permission", async () => {
  const f = mockFetch(200, {});
  vi.stubGlobal("fetch", f);
  await shareChat(3, "x@y.it", "write");
  const [url, opts] = f.mock.calls[0];
  expect(url).toBe("/api/chats/3/share");
  expect(JSON.parse(opts.body)).toEqual({ email: "x@y.it", permission: "write" });
});

test("listChats with status adds query", async () => {
  const f = mockFetch(200, []);
  vi.stubGlobal("fetch", f);
  await listChats("trashed");
  expect(f).toHaveBeenCalledWith("/api/chats?status=trashed", expect.objectContaining({ credentials: "include" }));
});

test("emptyTrash POSTs to /api/chats/empty-trash", async () => {
  const f = mockFetch(200, { status: "ok", deleted: 2 });
  vi.stubGlobal("fetch", f);
  await (await import("@/lib/api")).emptyTrash();
  const [url, opts] = f.mock.calls[0];
  expect(url).toBe("/api/chats/empty-trash"); expect(opts.method).toBe("POST");
});

test("adminCosts sends range and user filter", async () => {
  const f = mockFetch(200, { runs: 0 });
  vi.stubGlobal("fetch", f);
  const { adminCosts } = await import("@/lib/api");
  await adminCosts("7d", 3);
  expect(f).toHaveBeenCalledWith("/api/admin/costs?range=7d&user_id=3", expect.objectContaining({ credentials: "include" }));
});

test("adminCostOwners GETs the owners endpoint", async () => {
  const f = mockFetch(200, []);
  vi.stubGlobal("fetch", f);
  const { adminCostOwners } = await import("@/lib/api");
  await adminCostOwners();
  expect(f).toHaveBeenCalledWith("/api/admin/costs/owners", expect.objectContaining({ credentials: "include" }));
});

test("adminListUsers builds query string and returns envelope", async () => {
  const f = mockFetch(200, { items: [], total: 0, page: 2, page_size: 25 });
  vi.stubGlobal("fetch", f);
  const r = await adminListUsers({ q: "bo b", status: "active", page: 2, page_size: 25 });
  const url = (f.mock.calls[0][0] as string);
  expect(url).toContain("/api/admin/users?");
  expect(url).toContain("q=bo+b");
  expect(url).toContain("status=active");
  expect(r.page).toBe(2);
});

test("adminUsersCsvUrl encodes filters", () => {
  expect(adminUsersCsvUrl({ q: "x", role: "admin" }))
    .toBe("/api/admin/users/export.csv?q=x&role=admin");
});

test("adminCreateUser POSTs new user", async () => {
  const f = mockFetch(201, { id: 9, username: "carl", email: "c@x", is_admin: false, is_active: true });
  vi.stubGlobal("fetch", f);
  const { adminCreateUser } = await import("@/lib/api");
  await adminCreateUser({ username: "carl", email: "c@x", password: "pw", is_admin: false });
  const [url, opts] = f.mock.calls[0];
  expect(url).toBe("/api/admin/users"); expect(opts.method).toBe("POST");
  expect(JSON.parse(opts.body)).toEqual({ username: "carl", email: "c@x", password: "pw", is_admin: false });
});
