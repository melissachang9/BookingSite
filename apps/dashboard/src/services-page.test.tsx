import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AuthenticatedUser } from "@booking/shared-types";

import { ServicesPage } from "./services-page";
import { platformApi } from "./platform-api";

const ownerUser: AuthenticatedUser = {
  id: "user-1",
  tenantId: "tenant-1",
  tenantSlug: "brow-beauty-lab",
  email: "owner@browbeautylab.test",
  name: "Melissa Chang",
  role: "owner",
  permissions: [
    { key: "services.view", allowed: true },
    { key: "services.manage", allowed: true },
    { key: "settings.manage", allowed: true },
  ],
};

const readOnlyUser: AuthenticatedUser = {
  ...ownerUser,
  id: "user-2",
  email: "staff@browbeautylab.test",
  role: "staff",
  permissions: [
    { key: "services.view", allowed: false },
    { key: "services.manage", allowed: false },
  ],
};

const definition = {
  title: "Services",
  eyebrow: "Catalog",
  description: "Organize the menu customers see.",
};

const baseTenant: any = {
  id: "tenant-1",
  slug: "brow-beauty-lab",
  name: "Brow Beauty Lab",
  timeZone: "America/Los_Angeles",
  createdAt: "2026-01-01T00:00:00.000Z",
  updatedAt: "2026-01-01T00:00:00.000Z",
};

const baseCategories: any[] = [
  {
    id: "cat-brows",
    tenantId: "tenant-1",
    name: "Brows",
    sortOrder: 0,
    subheadline: "Shape, tint, and define",
    featuredLabel: "signature",
    createdAt: "",
    updatedAt: "",
  },
  {
    id: "cat-facials",
    tenantId: "tenant-1",
    name: "Facials",
    sortOrder: 1,
    subheadline: null,
    featuredLabel: null,
    createdAt: "",
    updatedAt: "",
  },
];

const baseLocations: any[] = [
  {
    id: "loc-1",
    tenantId: "tenant-1",
    name: "Downtown",
    timeZone: "America/Los_Angeles",
    isActive: true,
    createdAt: "",
    updatedAt: "",
  },
];

const baseProviders: any[] = [
  {
    id: "prov-1",
    tenantId: "tenant-1",
    userId: null,
    name: "Ava Rivera",
    email: "ava@example.com",
    isActive: true,
    isBookableOnline: true,
    serviceIds: ["svc-shape"],
    locationIds: ["loc-1"],
    createdAt: "",
    updatedAt: "",
  },
];

const baseServices: any[] = [
  {
    id: "svc-shape",
    tenantId: "tenant-1",
    name: "Brow Shape",
    description: "30-min shaping",
    durationMinutes: 30,
    setupBufferMinutes: 0,
    cleanupBufferMinutes: 0,
    priceCents: 5000,
    depositCents: 0,
    isActive: true,
    locationIds: ["loc-1"],
    formIds: [],
    categoryId: "cat-brows",
    sortOrder: 0,
    createdAt: "",
    updatedAt: "",
  },
  {
    id: "svc-facial",
    tenantId: "tenant-1",
    name: "Signature Facial",
    description: "",
    durationMinutes: 60,
    setupBufferMinutes: 15,
    cleanupBufferMinutes: 15,
    priceCents: 12000,
    depositCents: 2500,
    isActive: true,
    locationIds: ["loc-1"],
    formIds: [],
    categoryId: "cat-facials",
    sortOrder: 0,
    createdAt: "",
    updatedAt: "",
  },
  {
    id: "svc-loose",
    tenantId: "tenant-1",
    name: "Lash Tint",
    description: "",
    durationMinutes: 20,
    setupBufferMinutes: 0,
    cleanupBufferMinutes: 0,
    priceCents: 3500,
    depositCents: 0,
    isActive: true,
    locationIds: ["loc-1"],
    formIds: [],
    categoryId: null,
    sortOrder: 0,
    createdAt: "",
    updatedAt: "",
  },
];

function mockLoaders(overrides: {
  services?: any[];
  categories?: any[];
  forms?: any[];
} = {}) {
  vi.spyOn(platformApi, "getTenantBySlug").mockResolvedValue(baseTenant);
  vi.spyOn(platformApi, "listServices").mockResolvedValue({
    services: overrides.services ?? baseServices,
  } as any);
  vi.spyOn(platformApi, "listServiceCategories").mockResolvedValue({
    categories: overrides.categories ?? baseCategories,
  } as any);
  vi.spyOn(platformApi, "listLocations").mockResolvedValue({
    locations: baseLocations,
  } as any);
  vi.spyOn(platformApi, "listProvidersAdmin").mockResolvedValue({
    providers: baseProviders,
  } as any);
  vi.spyOn(platformApi, "getServiceProviderVariants").mockResolvedValue({
    variants: [],
  } as any);
  vi.spyOn(platformApi, "listForms").mockResolvedValue({
    items: overrides.forms ?? [],
  } as any);
}

beforeEach(() => {
  // jsdom doesn't define navigator.clipboard; provide a writable mock.
  Object.defineProperty(globalThis.navigator, "clipboard", {
    value: { writeText: vi.fn().mockResolvedValue(undefined) },
    configurable: true,
  });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ServicesPage", () => {
  it("renders the sidebar with categories, counts, and an Uncategorized bucket", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Brows")).toBeInTheDocument(),
    );

    // Categories are in group headers with counts
    expect(screen.getByText("Brows")).toBeInTheDocument();
    expect(screen.getByText("Facials")).toBeInTheDocument();
    // Uncategorized group shows when there are uncategorized services
    expect(screen.getByText("Uncategorized")).toBeInTheDocument();
  });

  it("renders category subheadline in the sidebar", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Brows")).toBeInTheDocument(),
    );

    expect(screen.getByText("Shape, tint, and define")).toBeInTheDocument();
  });

  it("renders featured label badge in the sidebar", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Brows")).toBeInTheDocument(),
    );

    expect(screen.getByText("Signature")).toBeInTheDocument();
  });

  it("does not render subheadline or badge when category has none", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Facials")).toBeInTheDocument(),
    );

    // Facials has no subheadline or featuredLabel (scoped to badges: "New" is
    // also the add-service button's label).
    expect(screen.queryByText("Most popular", { selector: ".cs-svc-badge" })).toBeNull();
    expect(screen.queryByText("New", { selector: ".cs-svc-badge" })).toBeNull();
    expect(screen.queryByText("Limited", { selector: ".cs-svc-badge" })).toBeNull();
  });

  it("shows all services grouped under their categories", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Brow Shape")).toBeInTheDocument(),
    );

    // All services are visible in the sidebar list
    expect(screen.getByText("Brow Shape")).toBeInTheDocument();
    expect(screen.getByText("Signature Facial")).toBeInTheDocument();
  });

  it("shows the direct scheduling link on each service card", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    // Click a service in the list to open its detail panel
    await waitFor(() =>
      expect(screen.getByText("Brow Shape")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));

    // The "Copy link" action is visible in the Online booking card
    await waitFor(() =>
      expect(screen.getByText("Copy link")).toBeInTheDocument(),
    );
  });

  it("copies the scheduling link to the clipboard", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    // Click a service in the list to open its detail panel
    await waitFor(() =>
      expect(screen.getByText("Brow Shape")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));

    await waitFor(() =>
      expect(screen.getByText("Copy link")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByText("Copy link"));
    await waitFor(() => expect(screen.getByText("Link copied!")).toBeInTheDocument());
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining("/services/svc-shape"),
    );
  });

  it("duplicates a service", async () => {
    mockLoaders();
    const duplicated = {
      ...baseServices[0],
      id: "svc-shape-copy",
      name: "Brow Shape (copy)",
      sortOrder: 1,
    };
    const duplicateSpy = vi
      .spyOn(platformApi, "duplicateService")
      .mockResolvedValue(duplicated as any);
    vi.spyOn(platformApi, "listServices").mockResolvedValueOnce({
      services: baseServices,
    } as any);
    vi.spyOn(platformApi, "listServices").mockResolvedValue({
      services: [...baseServices, duplicated],
    } as any);

    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    // Click a service in the list to open its detail panel
    await waitFor(() =>
      expect(screen.getByText("Brow Shape")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByText("Brow Shape"));

    const dupButtons = screen.getAllByRole("button", { name: "Duplicate" });
    fireEvent.click(dupButtons[0]);

    await waitFor(() => expect(duplicateSpy).toHaveBeenCalledWith(
      "brow-beauty-lab",
      "svc-shape",
    ));
  });

  it("hides manage actions for users without services.manage", async () => {
    mockLoaders();
    const viewOnly: AuthenticatedUser = {
      ...ownerUser,
      permissions: [
        { key: "services.view", allowed: true },
        { key: "services.manage", allowed: false },
      ],
    };
    render(<ServicesPage definition={definition} currentUser={viewOnly} />);

    // Click a service in the list to open its detail panel
    await waitFor(() =>
      expect(screen.getByText("Brow Shape")).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByText("Brow Shape"));

    expect(screen.queryByRole("button", { name: /\+ Add category/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /\+ Add service/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Duplicate" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("saves a featured label from the Details tab", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("button", { name: "Most popular" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ featuredLabel: "most_popular" });
  });

  it("renames a service by clicking its title, and the Service name field follows", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));

    fireEvent.click(screen.getByRole("button", { name: "Brow Shape", description: "Click to rename" }));
    const titleInput = screen.getByLabelText("Service name", { selector: "input.cs-svc-detail-head__name-input" });
    fireEvent.change(titleInput, { target: { value: "Brow Sculpt" } });
    fireEvent.keyDown(titleInput, { key: "Enter" });

    expect(screen.getByRole("button", { name: "Brow Sculpt" })).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Service name")).toHaveValue("Brow Sculpt");

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ name: "Brow Sculpt" });
  });

  it("keeps the old name when the title is emptied or Escape is pressed", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));

    fireEvent.click(screen.getByRole("button", { name: "Brow Shape", description: "Click to rename" }));
    let input = screen.getByLabelText("Service name", { selector: "input.cs-svc-detail-head__name-input" });
    fireEvent.change(input, { target: { value: "   " } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByPlaceholderText("Service name")).toHaveValue("Brow Shape");

    fireEvent.click(screen.getByRole("button", { name: "Brow Shape", description: "Click to rename" }));
    input = screen.getByLabelText("Service name", { selector: "input.cs-svc-detail-head__name-input" });
    fireEvent.change(input, { target: { value: "Something else" } });
    fireEvent.keyDown(input, { key: "Escape" });
    expect(screen.getByPlaceholderText("Service name")).toHaveValue("Brow Shape");
  });

  it("does not let people without services.manage rename from the title", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={{ ...ownerUser, permissions: ownerUser.permissions.map((p) => ({ ...p, allowed: p.key === "services.view" })) }} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    expect(screen.queryByRole("button", { name: "Brow Shape", description: "Click to rename" })).not.toBeInTheDocument();
  });

  it("adds a category from the service's category list and selects it", async () => {
    mockLoaders();
    const createSpy = vi
      .spyOn(platformApi, "createServiceCategory")
      .mockResolvedValue({ id: "cat-new", name: "Lamination" } as any);
    vi.spyOn(platformApi, "listServiceCategories").mockResolvedValue({
      categories: [...baseCategories, { id: "cat-new", tenantId: "tenant-1", name: "Lamination", sortOrder: 2, createdAt: "", updatedAt: "" }],
    } as any);
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));

    const select = screen.getByRole("combobox", { name: /Category/ });
    expect(within(select).getByRole("option", { name: "+ Add a category…" })).toBeInTheDocument();
    fireEvent.change(select, { target: { value: "__add_category__" } });

    const input = screen.getByLabelText("New category name");
    fireEvent.change(input, { target: { value: "  Lamination " } });
    // Enter adds the category and does not save the whole service.
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith("brow-beauty-lab", { name: "Lamination" }));
    await waitFor(() => expect(screen.getByRole("combobox", { name: /Category/ })).toHaveValue("cat-new"));
    expect(updateSpy).not.toHaveBeenCalled();
  });

  it("shows why a new category could not be added and keeps the form open", async () => {
    mockLoaders();
    vi.spyOn(platformApi, "createServiceCategory").mockRejectedValue(new Error("That category already exists."));
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.change(screen.getByRole("combobox", { name: /Category/ }), { target: { value: "__add_category__" } });
    fireEvent.change(screen.getByLabelText("New category name"), { target: { value: "Brows" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That category already exists.");
    expect(screen.getByLabelText("New category name")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("combobox", { name: /Category/ })).toBeInTheDocument();
  });

  it("saves, and clears, what a service costs to deliver", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    const cost = screen.getByLabelText(/Cost to deliver/);
    expect(cost).toHaveValue(null); // nothing entered yet
    fireEvent.change(cost, { target: { value: "12.50" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ costCents: 1250 });
    expect(updateSpy.mock.calls[0][2]).not.toHaveProperty("clearCost");
  });

  it("clears the cost when the field is emptied", async () => {
    mockLoaders({ services: baseServices.map((svc: any) => (svc.id === "svc-shape" ? { ...svc, costCents: 800 } : svc)) });
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    const cost = screen.getByLabelText(/Cost to deliver/);
    expect(cost).toHaveValue(8);
    fireEvent.change(cost, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ clearCost: true });
  });

  it("requires a client-facing form for the service on save", async () => {
    mockLoaders({
      forms: [
        { id: "form-intake", name: "General skin intake", scope: "customer", isActive: true, customerPromptTiming: "pre_visit", appliesToAllServices: false, serviceIds: ["svc-facial"] },
        { id: "form-notes", name: "Provider notes", scope: "internal", isActive: true, appliesToAllServices: false, serviceIds: [] },
      ],
    });
    vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    const formSpy = vi.spyOn(platformApi, "updateForm").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    // Internal forms never show up as client requirements.
    await waitFor(() => expect(screen.getByText("General skin intake")).toBeInTheDocument());
    expect(screen.queryByText("Provider notes")).toBeNull();

    fireEvent.click(screen.getByRole("checkbox", { name: /General skin intake/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(formSpy).toHaveBeenCalledWith(
      "brow-beauty-lab",
      "form-intake",
      { serviceIds: ["svc-facial", "svc-shape"] },
    ));
  });

  it("adds an add-on from the Add-ons tab", async () => {
    mockLoaders();
    vi.spyOn(platformApi, "listServiceAddOnsManaged").mockResolvedValue({ items: [] } as any);
    const createSpy = vi.spyOn(platformApi, "createServiceAddOn").mockResolvedValue({
      id: "addon-1", tenantId: "tenant-1", serviceId: "svc-shape", createdAt: "", updatedAt: "",
      name: "Brow lamination", description: null, priceCents: 4000, durationMinutes: 15, isActive: true, sortOrder: 0,
    } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Add-ons" }));
    fireEvent.click(await screen.findByRole("button", { name: "+ Add add-on" }));

    const form = screen.getByRole("group", { name: "New add-on" });
    fireEvent.change(within(form).getByPlaceholderText("e.g. LED therapy"), { target: { value: "Brow lamination" } });
    fireEvent.change(within(form).getByPlaceholderText("0.00"), { target: { value: "40" } });
    fireEvent.change(within(form).getByDisplayValue("0"), { target: { value: "15" } });
    fireEvent.change(within(form).getByLabelText("Add-on cost to deliver"), { target: { value: "6" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add add-on" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith("brow-beauty-lab", "svc-shape", {
      name: "Brow lamination", priceCents: 4000, durationMinutes: 15, description: null, costCents: 600,
    }));
    expect(await screen.findByText("Brow lamination")).toBeInTheDocument();
  });

  it("starts an add-on from a service that is already set up", async () => {
    mockLoaders();
    vi.spyOn(platformApi, "listServiceAddOnsManaged").mockResolvedValue({ items: [] } as any);
    const createSpy = vi.spyOn(platformApi, "createServiceAddOn").mockResolvedValue({
      id: "addon-2", tenantId: "tenant-1", serviceId: "svc-shape", createdAt: "", updatedAt: "",
      name: "Facial", description: null, priceCents: 0, durationMinutes: 0, isActive: true, sortOrder: 0,
    } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Add-ons" }));
    fireEvent.click(await screen.findByRole("button", { name: "+ Add add-on" }));

    const form = screen.getByRole("group", { name: "New add-on" });
    const picker = within(form).getByRole("combobox", { name: "Start from an existing service" });
    // The service being edited can't be its own add-on.
    expect(within(picker).queryByRole("option", { name: /Brow Shape/ })).toBeNull();
    const option = within(picker).getAllByRole("option").find((o) => o.textContent?.startsWith("Signature Facial"));
    expect(option).toBeDefined();
    fireEvent.change(picker, { target: { value: (option as HTMLOptionElement).value } });

    expect(within(form).getByPlaceholderText("e.g. LED therapy")).toHaveValue("Signature Facial");
    fireEvent.click(within(form).getByRole("button", { name: "Add add-on" }));
    await waitFor(() => expect(createSpy).toHaveBeenCalled());
    expect(createSpy.mock.calls[0]![2]).toMatchObject({ name: "Signature Facial", priceCents: 12000, durationMinutes: 60 });
  });

  it("adds equipment inline from the Resources tab and ticks it", async () => {
    mockLoaders();
    vi.spyOn(platformApi, "listResources").mockResolvedValue({ items: [] } as any);
    vi.spyOn(platformApi, "getServiceResources").mockResolvedValue({ serviceId: "svc-shape", resources: [] } as any);
    const createSpy = vi.spyOn(platformApi, "createResource").mockResolvedValue({
      id: "res-1", tenantId: "tenant-1", createdAt: "", updatedAt: "",
      name: "LED panel", kind: "equipment", isActive: true, locationId: null, notes: null, quantity: 2,
    } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Resources" }));
    fireEvent.click(await screen.findByRole("button", { name: "+ Add equipment" }));

    const form = screen.getByRole("group", { name: "New equipment" });
    fireEvent.change(within(form).getByPlaceholderText("e.g. LED panel"), { target: { value: "LED panel" } });
    fireEvent.change(within(form).getByDisplayValue("1"), { target: { value: "2" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add equipment" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith("brow-beauty-lab", expect.objectContaining({
      name: "LED panel", kind: "equipment", quantity: 2,
    })));
    expect(await screen.findByRole("checkbox", { name: "Toggle LED panel" })).toBeChecked();
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
  });

  it("can delete a category and leave its services uncategorised", async () => {
    mockLoaders();
    const deleteSpy = vi.spyOn(platformApi, "deleteServiceCategory").mockResolvedValue(undefined);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete category" });
    fireEvent.click(within(dialog).getByRole("radio", { name: "Leave them uncategorised" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete category" }));

    await waitFor(() => expect(deleteSpy).toHaveBeenCalledWith("brow-beauty-lab", "cat-brows", { moveToCategoryId: undefined }));
  });

  it("opens the category editor from the category name", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows" }));

    expect(await screen.findByDisplayValue("Shape, tint, and define")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeInTheDocument();
  });

  it("saves what's taken at booking from the Online booking tab", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));
    fireEvent.click(await screen.findByRole("radio", { name: /Partial payment — %/ }));
    fireEvent.change(screen.getByLabelText("Partial payment percentage"), { target: { value: "30" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ bookingPaymentMode: "partial_percent", bookingPaymentPercent: 30 });
  });

  it("defaults a service to its category's payment rule and keeps following it when saved", async () => {
    mockLoaders({
      categories: [
        { ...baseCategories[0], bookingPaymentMode: "partial_flat", bookingPaymentValueCents: 4000 },
        baseCategories[1],
      ],
    });
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));

    // The category's rule is the current choice; there is no separate "same as" button.
    expect(await screen.findByRole("radio", { name: /Partial payment — \$/ })).toBeChecked();
    expect(screen.getByLabelText("Partial payment amount")).toHaveValue("40.00");
    expect(screen.queryByRole("radio", { name: /Same as/ })).toBeNull();
    // Payment and card on file both say they are following the category.
    expect(screen.getAllByText(/Following Brows/)).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    const body = updateSpy.mock.calls[0][2] as any;
    expect(body.inheritBookingPayment).toBe(true);
    expect(body.inheritRequireCardOnFile).toBe(true);
    expect(body.bookingPaymentMode).toBeUndefined();
  });

  it("makes the payment rule the service's own once it is changed from the category's", async () => {
    mockLoaders({
      categories: [{ ...baseCategories[0], bookingPaymentMode: "full" }, baseCategories[1]],
    });
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));
    expect(await screen.findByRole("radio", { name: /Full payment/ })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "No payment required at booking" }));
    // Only card on file still follows the category.
    expect(screen.getAllByText(/Following Brows/)).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    const body = updateSpy.mock.calls[0][2] as any;
    expect(body.bookingPaymentMode).toBe("none");
    expect(body.inheritBookingPayment).toBeUndefined();
  });

  it("requires an amount for a fixed payment on a service", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));
    fireEvent.click(await screen.findByRole("radio", { name: /Partial payment — \$/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Enter the amount to take at booking.")).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();
  });

  it("saves online booking rules and required forms on a category", async () => {
    mockLoaders({
      forms: [
        { id: "form-consent", name: "Brow consent", scope: "customer", isActive: true, appliesToAllServices: false, serviceIds: [], categoryIds: [], customerPromptTiming: "pre_booking" },
      ],
    });
    const updateCategory = vi.spyOn(platformApi, "updateServiceCategory").mockResolvedValue({} as any);
    const updateForm = vi.spyOn(platformApi, "updateForm").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows" }));

    fireEvent.click(await screen.findByRole("radio", { name: "Full payment" }));
    fireEvent.click(screen.getByRole("button", { name: "Category require card on file toggle" }));
    fireEvent.click(screen.getByRole("radio", { name: "Hide artist selection" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /Brow consent/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateCategory).toHaveBeenCalledTimes(1));
    expect(updateCategory.mock.calls[0][2]).toMatchObject({
      bookingPaymentMode: "full",
      requireCardOnFile: true,
      providerSelectionMode: "hide",
    });
    await waitFor(() =>
      expect(updateForm).toHaveBeenCalledWith("brow-beauty-lab", "form-consent", { categoryIds: ["cat-brows"] }),
    );
  });

  it("shows a category's saved payment rule as selected", async () => {
    mockLoaders({
      categories: [{ ...baseCategories[0], bookingPaymentMode: "full" }, baseCategories[1]],
    });
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows" }));
    expect(await screen.findByRole("radio", { name: "Full payment" })).toBeChecked();
    expect(screen.queryByText(/Not set — services here take no payment/)).toBeNull();
  });

  it("marks forms a service's category requires as required by the category", async () => {
    mockLoaders({
      forms: [
        { id: "form-consent", name: "Brow consent", scope: "customer", isActive: true, appliesToAllServices: false, serviceIds: [], categoryIds: ["cat-brows"], customerPromptTiming: "pre_booking" },
      ],
    });
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));

    expect(await screen.findByText("Category: Brows")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /Brow consent/ })).toBeChecked();
  });

  it("lets one service opt out of a form required for all services, and back in", async () => {
    const updateForm = vi.spyOn(platformApi, "updateForm").mockResolvedValue({} as any);
    vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    mockLoaders({
      forms: [
        { id: "f-all", name: "Health history", scope: "customer", isActive: true, appliesToAllServices: true, serviceIds: [], categoryIds: [], excludedServiceIds: ["svc-other"], customerPromptTiming: "pre_booking" },
      ],
    });
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    const box = await screen.findByRole("checkbox", { name: /Health history/ });
    expect(box).toBeChecked();
    expect(box).toBeEnabled();

    fireEvent.click(box);
    expect(box).not.toBeChecked();
    expect(screen.getByText("Not required for this service")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateForm).toHaveBeenCalledTimes(1));
    expect(updateForm).toHaveBeenCalledWith("brow-beauty-lab", "f-all", { excludedServiceIds: ["svc-other", "svc-shape"] });
  });

  it("says where every required form on a service comes from", async () => {
    mockLoaders({
      services: baseServices.map((svc) => (svc.id === "svc-shape" ? { ...svc, formIds: ["f-svc"] } : svc)),
      forms: [
        { id: "f-all", name: "Health history", scope: "customer", isActive: true, appliesToAllServices: true, serviceIds: [], categoryIds: [], customerPromptTiming: "pre_booking" },
        { id: "f-cat", name: "Brow consent", scope: "customer", isActive: true, appliesToAllServices: false, serviceIds: [], categoryIds: ["cat-brows"], customerPromptTiming: "pre_booking" },
        { id: "f-svc", name: "Patch test", scope: "customer", isActive: true, appliesToAllServices: false, serviceIds: ["svc-shape"], categoryIds: [], customerPromptTiming: "pre_booking" },
        { id: "f-none", name: "Unused waiver", scope: "customer", isActive: true, appliesToAllServices: false, serviceIds: [], categoryIds: [], customerPromptTiming: "pre_booking" },
      ],
    });
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));

    const row = (name: RegExp) => screen.getByRole("checkbox", { name }).closest(".cs-svc-form-row") as HTMLElement;
    expect(await screen.findByText("All services")).toBeInTheDocument();
    expect(within(row(/Health history/)).getByText("All services")).toBeInTheDocument();
    expect(within(row(/Health history/)).getByText("Change on the Forms page")).toBeInTheDocument();
    expect(within(row(/Brow consent/)).getByText("Category: Brows")).toBeInTheDocument();
    expect(within(row(/Patch test/)).getByText("This service")).toBeInTheDocument();
    expect(within(row(/Unused waiver/)).getByText("Not required")).toBeInTheDocument();
  });

  it("opens the category that requires a form", async () => {
    mockLoaders({
      forms: [
        { id: "f-cat", name: "Brow consent", scope: "customer", isActive: true, appliesToAllServices: false, serviceIds: [], categoryIds: ["cat-brows"], customerPromptTiming: "pre_booking" },
      ],
    });
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(await screen.findByRole("button", { name: "Open category" }));

    expect(await screen.findByRole("heading", { name: "Brows" })).toBeInTheDocument();
  });

  it("lets the category booking link be edited and saved", async () => {
    mockLoaders({ categories: [{ ...baseCategories[0], slug: "brows" }, baseCategories[1]] });
    const updateCategory = vi.spyOn(platformApi, "updateServiceCategory").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows" }));
    const link = await screen.findByLabelText("Category link");
    expect(link).toHaveValue("brows");
    fireEvent.change(link, { target: { value: "Brow Studio" } });
    expect(link).toHaveValue("brow-studio");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateCategory).toHaveBeenCalledTimes(1));
    expect(updateCategory.mock.calls[0][2]).toMatchObject({ slug: "brow-studio" });
  });

  it("edits a provider's deposit from the service's Staff tab", async () => {
    mockLoaders();
    const replaceSpy = vi.spyOn(platformApi, "replaceServiceProviderVariants").mockResolvedValue({
      variants: [{ providerId: "prov-1", priceCents: null, durationMinutes: null, depositCents: 1500, commissionFlatCents: null, commissionBasisPoints: null }],
    } as any);
    vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Staff" }));
    fireEvent.change(await screen.findByLabelText("Ava Rivera deposit"), { target: { value: "15.00" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(replaceSpy).toHaveBeenCalledTimes(1));
    expect(replaceSpy.mock.calls[0][2]).toMatchObject({
      variants: [expect.objectContaining({ providerId: "prov-1", depositCents: 1500 })],
    });
  });

  it("shows the service's own price, duration and deposit for staff who offer it", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Staff" }));

    expect(await screen.findByLabelText("Ava Rivera price")).toHaveValue("50.00");
    expect(screen.getByLabelText("Ava Rivera duration")).toHaveValue("30");
    expect(screen.getByLabelText("Ava Rivera deposit")).toHaveValue("0.00");
  });

  it("starts a newly enabled staff member on the service's values", async () => {
    mockLoaders();
    const updateProvider = vi.spyOn(platformApi, "updateProvider").mockResolvedValue({} as any);
    vi.mocked(platformApi.listProvidersAdmin).mockResolvedValue({
      providers: [{ ...baseProviders[0], serviceIds: [] }],
    } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Signature Facial")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Signature Facial"));
    fireEvent.click(screen.getByRole("tab", { name: "Staff" }));
    vi.mocked(platformApi.listProvidersAdmin).mockResolvedValue({
      providers: [{ ...baseProviders[0], serviceIds: ["svc-facial"] }],
    } as any);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Toggle Ava Rivera" }));

    await waitFor(() => expect(updateProvider).toHaveBeenCalledTimes(1));
    expect(await screen.findByLabelText("Ava Rivera price")).toHaveValue("120.00");
    expect(screen.getByLabelText("Ava Rivera duration")).toHaveValue("60");
    expect(screen.getByLabelText("Ava Rivera deposit")).toHaveValue("25.00");
  });

  it("saves the details when the operator moves to another tab", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Lash Tint")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Lash Tint"));
    fireEvent.change(await screen.findByLabelText("Service name"), { target: { value: "Lash Lift" } });
    fireEvent.click(screen.getByRole("tab", { name: "Staff" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ name: "Lash Lift" });
    expect(await screen.findByRole("tab", { name: "Staff", selected: true })).toBeInTheDocument();
  });

  it("saves staff pricing when the operator moves to another tab", async () => {
    mockLoaders();
    const replaceSpy = vi.spyOn(platformApi, "replaceServiceProviderVariants").mockResolvedValue({
      variants: [{ providerId: "prov-1", priceCents: 6000, durationMinutes: null, depositCents: null, commissionFlatCents: null, commissionBasisPoints: null }],
    } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Staff" }));
    fireEvent.change(await screen.findByLabelText("Ava Rivera price"), { target: { value: "60.00" } });
    fireEvent.click(screen.getByRole("tab", { name: "Details" }));

    await waitFor(() => expect(replaceSpy).toHaveBeenCalledTimes(1));
    expect(replaceSpy.mock.calls[0][2]).toMatchObject({
      variants: [expect.objectContaining({ providerId: "prov-1", priceCents: 6000 })],
    });
  });

  it("does not save when the operator switches tabs without changing anything", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Lash Tint")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Lash Tint"));
    fireEvent.click(await screen.findByRole("tab", { name: "Staff" }));

    expect(await screen.findByRole("tab", { name: "Staff", selected: true })).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();
  });

  it("offers Save on the Staff tab", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Lash Tint")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Lash Tint"));
    fireEvent.click(await screen.findByRole("tab", { name: "Staff" }));

    expect(await screen.findByRole("button", { name: "Save" })).toBeInTheDocument();
  });

  it("removes an unsaved new service when its screen is closed", async () => {
    mockLoaders();
    vi.spyOn(platformApi, "createService").mockResolvedValue({ id: "svc-created" } as any);
    const deleteSpy = vi.spyOn(platformApi, "deleteService").mockResolvedValue(undefined as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "New service" }));
    await waitFor(() => expect(platformApi.createService).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByText("Brow Shape"));

    await waitFor(() => expect(deleteSpy).toHaveBeenCalledWith("brow-beauty-lab", "svc-created"));
  });

  it("keeps a new service once it has been saved on purpose", async () => {
    const created = { ...baseServices[2], id: "svc-created", name: "New Service" };
    mockLoaders();
    vi.spyOn(platformApi, "createService").mockResolvedValue(created as any);
    vi.mocked(platformApi.listServices).mockResolvedValue({ services: [...baseServices, created] } as any);
    vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    const deleteSpy = vi.spyOn(platformApi, "deleteService").mockResolvedValue(undefined as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "New service" }));
    await screen.findByLabelText("Service name");
    fireEvent.click(screen.getByRole("tab", { name: "Staff" }));
    fireEvent.click(await screen.findByRole("button", { name: "Save" }));
    await waitFor(() => expect(platformApi.updateService).toHaveBeenCalled());
    fireEvent.click(screen.getByText("Brow Shape"));

    await screen.findByRole("heading", { name: "Brow Shape", level: 4 });
    expect(deleteSpy).not.toHaveBeenCalled();
  });

  it("selects the price when it is clicked so typing replaces it", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    const price = (await screen.findByLabelText(/^Price/)) as HTMLInputElement;
    // jsdom reports no selection range for number inputs, so watch for select() itself.
    const selectSpy = vi.spyOn(price, "select");
    fireEvent.focus(price);

    expect(selectSpy).toHaveBeenCalledTimes(1);
  });

  it("starts a flat pay amount from the staff member's percentage pay at this treatment's price", async () => {
    mockLoaders();
    vi.mocked(platformApi.listProvidersAdmin).mockResolvedValue({
      providers: [{ ...baseProviders[0], compensationMode: "service_percent", compensationServicePercentBp: 4000 }],
    } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Staff" }));
    fireEvent.click(await screen.findByRole("button", { name: "Open settings for Ava Rivera" }));
    fireEvent.click(await screen.findByRole("button", { name: "Flat per booking" }));

    // 40% of the $50.00 Brow Shape.
    expect(await screen.findByLabelText("Ava Rivera pay flat amount")).toHaveValue("20.00");
  });

  it("starts a percent pay from the staff member's flat pay at this treatment's price", async () => {
    mockLoaders();
    vi.mocked(platformApi.listProvidersAdmin).mockResolvedValue({
      providers: [{ ...baseProviders[0], compensationMode: "flat_per_booking", compensationFlatCents: 1500 }],
    } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Staff" }));
    fireEvent.click(await screen.findByRole("button", { name: "Open settings for Ava Rivera" }));
    fireEvent.click(await screen.findByRole("button", { name: "% of price" }));

    // $15.00 of the $50.00 Brow Shape.
    expect(await screen.findByLabelText("Ava Rivera pay percent")).toHaveValue("30");
  });

  it("turns financing on for a whole category", async () => {
    mockLoaders();
    const updateCategory = vi.spyOn(platformApi, "updateServiceCategory").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows" }));
    const toggle = await screen.findByRole("button", { name: "Category financing toggle" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateCategory).toHaveBeenCalledTimes(1));
    expect(updateCategory.mock.calls[0][2]).toMatchObject({ financingMode: "on" });
  });

  it("turns a category's financing back off", async () => {
    mockLoaders({ categories: [{ ...baseCategories[0], financingMode: "on" }, baseCategories[1]] });
    const updateCategory = vi.spyOn(platformApi, "updateServiceCategory").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows" }));
    const toggle = await screen.findByRole("button", { name: "Category financing toggle" });
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateCategory).toHaveBeenCalledTimes(1));
    expect(updateCategory.mock.calls[0][2]).toMatchObject({ clearFinancing: true });
  });

  it("lets one service show financing when its category does not", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));
    expect(await screen.findByText(/Brows doesn.t offer financing/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Financing"), { target: { value: "on" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ financingMode: "on" });
    expect(updateSpy.mock.calls[0][2]).not.toHaveProperty("financingUrl");
  });

  it("lets a service hide financing or use its own link", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));
    fireEvent.change(await screen.findByLabelText("Financing"), { target: { value: "custom" } });
    fireEvent.change(screen.getByLabelText("Link for this service"), { target: { value: "https://other.example.com/apply" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({
      financingMode: "custom",
      financingUrl: "https://other.example.com/apply",
    });
  });

  it("follows the studio financing setting unless the service changes it", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));
    expect(await screen.findByLabelText("Financing")).toHaveValue("");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ inheritFinancing: true });
    expect(updateSpy.mock.calls[0][2]).not.toHaveProperty("financingMode");
  });

  it("will not save a service's own financing link that is not a web address", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    fireEvent.click(screen.getByRole("tab", { name: "Online booking" }));
    fireEvent.change(await screen.findByLabelText("Financing"), { target: { value: "custom" } });
    fireEvent.change(screen.getByLabelText("Link for this service"), { target: { value: "javascript:alert(1)" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText(/web address starting with http/i)).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();
  });

  it("names a new service so it never clashes with an existing one", async () => {
    mockLoaders({
      services: [...baseServices, { ...baseServices[2], id: "svc-new", name: "New Service" }],
    });
    const createSpy = vi.spyOn(platformApi, "createService").mockResolvedValue({ id: "svc-created" } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "New service" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(1));
    expect(createSpy.mock.calls[0][1]).toMatchObject({ name: "New Service 2" });
  });

  it("tries the next name when a hidden service already holds the first", async () => {
    mockLoaders();
    const conflict = Object.assign(new Error("A service with this name already exists for the tenant."), { status: 409 });
    const createSpy = vi
      .spyOn(platformApi, "createService")
      .mockRejectedValueOnce(conflict)
      .mockResolvedValueOnce({ id: "svc-created" } as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "New service" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(2));
    expect(createSpy.mock.calls[0][1]).toMatchObject({ name: "New Service" });
    expect(createSpy.mock.calls[1][1]).toMatchObject({ name: "New Service 2" });
  });

  it("keeps the service heading and category label in step with the form as it is edited", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Lash Tint")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Lash Tint"));
    const heading = await screen.findByRole("heading", { name: "Lash Tint", level: 4 });
    expect(screen.getByText("Uncategorized", { selector: ".cs-svc-detail-head__eyebrow" })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Service name"), { target: { value: "Microneedling" } });
    expect(heading).toHaveTextContent("Microneedling");
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "cat-facials" } });
    expect(screen.getByText("Facials", { selector: ".cs-svc-detail-head__eyebrow" })).toBeInTheDocument();
  });

  it("offers the booking link in a category's more-actions menu", async () => {
    mockLoaders({ categories: [{ ...baseCategories[0], slug: "brows" }, baseCategories[1]] });
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows" }));
    fireEvent.click(await screen.findByRole("button", { name: "More category actions" }));
    expect(screen.getByRole("menuitem", { name: "View booking page" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Delete category" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("menuitem", { name: "Copy booking link" }));

    await waitFor(() =>
      expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringMatching(/\/brow-beauty-lab\/c\/brows$/)),
    );
  });

  it("opens a category's settings from the list menu", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Facials")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Facials actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Settings" }));

    expect(await screen.findByLabelText("Category name")).toHaveValue("Facials");
    expect(screen.getByRole("button", { name: "More category actions" })).toBeInTheDocument();
  });

  it("copies a category's booking link from the list menu", async () => {
    mockLoaders({ categories: [{ ...baseCategories[0], slug: "brows" }, baseCategories[1]] });
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brows")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Brows actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Copy booking link" }));

    await waitFor(() =>
      expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringMatching(/\/brow-beauty-lab\/c\/brows$/)),
    );
    expect(await screen.findByText("Booking link for Brows copied.")).toBeInTheDocument();
  });

  it("lets tax be switched off for a service and saves it as the service's own", async () => {
    mockLoaders();
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    const toggle = await screen.findByRole("button", { name: "Charge tax toggle" });
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/Following Brows\./)).toBeInTheDocument();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("No tax is added to this service.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ isTaxable: false });
  });

  it("shows a service following a non-taxable category and keeps following it when saved", async () => {
    mockLoaders({ categories: [{ ...baseCategories[0], isTaxable: false }, baseCategories[1]] });
    const updateSpy = vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Brow Shape"));
    const toggle = await screen.findByRole("button", { name: "Charge tax toggle" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(updateSpy.mock.calls[0][2]).toMatchObject({ inheritIsTaxable: true });
  });

  it("saves a category as not charging tax", async () => {
    mockLoaders();
    const updateCategory = vi.spyOn(platformApi, "updateServiceCategory").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Facials")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Facials" }));
    const toggle = await screen.findByRole("button", { name: "Category charge tax toggle" });
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateCategory).toHaveBeenCalledTimes(1));
    expect(updateCategory.mock.calls[0][2]).toMatchObject({ isTaxable: false });
  });

  it("turns a category's tax setting back to the default when it is switched on again", async () => {
    mockLoaders({ categories: [baseCategories[0], { ...baseCategories[1], isTaxable: false }] });
    const updateCategory = vi.spyOn(platformApi, "updateServiceCategory").mockResolvedValue({} as any);
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() => expect(screen.getByText("Facials")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Facials" }));
    const toggle = await screen.findByRole("button", { name: "Category charge tax toggle" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(updateCategory).toHaveBeenCalledTimes(1));
    expect(updateCategory.mock.calls[0][2]).toMatchObject({ clearIsTaxable: true });
  });

  describe("provider settings panel on the Staff tab", () => {
    const provider = {
      ...baseProviders[0],
      description: "Lead therapist",
      isBookableOnline: true,
      bookingSlug: "ava",
      bookingUrl: "https://shop.example.com/brow-beauty-lab/p/ava",
      compensationMode: "service_percent",
      compensationServicePercentBp: 4000,
    };

    async function openPanel(providers: any[] = [provider]) {
      mockLoaders();
      vi.spyOn(platformApi, "listProvidersAdmin").mockResolvedValue({ providers } as any);
      render(<ServicesPage definition={definition} currentUser={ownerUser} />);
      await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
      fireEvent.click(screen.getByText("Brow Shape"));
      fireEvent.click(screen.getByRole("tab", { name: "Staff" }));
      fireEvent.click(await screen.findByRole("button", { name: "Open settings for Ava Rivera" }));
      return screen.findByRole("complementary", { name: "Ava Rivera settings" });
    }

    it("opens when a provider is clicked and shows their pay, online booking and link", async () => {
      const panel = await openPanel();
      expect(within(panel).getByText("Pay for this treatment")).toBeInTheDocument();
      expect(within(panel).getByRole("button", { name: "Staff default" })).toHaveAttribute("aria-pressed", "true");
      expect(within(panel).getByText("40% of service revenue")).toBeInTheDocument();
      expect(within(panel).getByRole("link", { name: "Edit in Staff" })).toHaveAttribute(
        "href",
        "/staff?provider=prov-1&tab=compensation",
      );
      // 40% of the $50.00 service price.
      expect(within(panel).getByText("$20.00")).toBeInTheDocument();
      expect(within(panel).getByRole("button", { name: "Ava Rivera bookable online toggle" })).toHaveAttribute("aria-pressed", "true");
      expect(within(panel).getByLabelText("Ava Rivera booking link")).toHaveValue("ava");

      fireEvent.click(within(panel).getByRole("button", { name: "Done" }));
      expect(screen.queryByRole("complementary", { name: "Ava Rivera settings" })).toBeNull();
    });

    it("sets a percent or flat pay override for this treatment and saves it with the variants", async () => {
      const panel = await openPanel();
      const replaceSpy = vi.spyOn(platformApi, "replaceServiceProviderVariants").mockResolvedValue({ variants: [] } as any);
      vi.spyOn(platformApi, "updateService").mockResolvedValue({} as any);

      fireEvent.click(within(panel).getByRole("button", { name: "% of price" }));
      fireEvent.change(within(panel).getByLabelText("Ava Rivera pay percent"), { target: { value: "50" } });
      expect(within(panel).getByText("$25.00")).toBeInTheDocument();
      fireEvent.click(within(panel).getByRole("button", { name: "Flat per booking" }));
      fireEvent.change(within(panel).getByLabelText("Ava Rivera pay flat amount"), { target: { value: "12" } });
      expect(within(panel).getByText("$12.00")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Save" }));

      await waitFor(() => expect(replaceSpy).toHaveBeenCalledTimes(1));
      expect(replaceSpy.mock.calls[0][2]).toMatchObject({
        variants: [expect.objectContaining({ providerId: "prov-1", commissionFlatCents: 1200, commissionBasisPoints: null })],
      });
    });

    it("lets the booking link be edited and saved", async () => {
      const panel = await openPanel();
      const updateProvider = vi.spyOn(platformApi, "updateProvider").mockResolvedValue({} as any);
      // Both buttons are always there; Save only does something once the ending changes.
      expect(within(panel).getByRole("button", { name: "Save link" })).toBeDisabled();
      expect(within(panel).getByRole("button", { name: "Copy link" })).toBeEnabled();

      fireEvent.change(within(panel).getByLabelText("Ava Rivera booking link"), { target: { value: "Ava Brow Studio" } });
      expect(within(panel).getByLabelText("Ava Rivera booking link")).toHaveValue("ava-brow-studio");
      // A link that isn't saved yet can't be copied.
      expect(within(panel).getByRole("button", { name: "Copy link" })).toBeDisabled();
      fireEvent.click(within(panel).getByRole("button", { name: "Save link" }));

      await waitFor(() =>
        expect(updateProvider).toHaveBeenCalledWith("brow-beauty-lab", "prov-1", { bookingSlug: "ava-brow-studio" }),
      );
    });

    it("shows the same two buttons for every provider and never carries a draft to someone else", async () => {
      const other = { ...provider, id: "prov-2", name: "Ben Cole", bookingSlug: null, bookingUrl: null, serviceIds: ["svc-shape"] };
      const panel = await openPanel([provider, other]);
      fireEvent.change(within(panel).getByLabelText("Ava Rivera booking link"), { target: { value: "draft-only" } });
      expect(within(panel).getByRole("button", { name: "Save link" })).toBeEnabled();

      // Only the chosen artist is listed while their panel is open; go back to the full list to pick someone else.
      expect(screen.queryByRole("button", { name: "Open settings for Ben Cole" })).not.toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "← All staff" }));
      fireEvent.click(screen.getByRole("button", { name: "Open settings for Ben Cole" }));
      const benPanel = await screen.findByRole("complementary", { name: "Ben Cole settings" });
      expect(within(benPanel).getByLabelText("Ben Cole booking link")).toHaveValue("");
      // No link yet: Save and Copy are both there, neither usable until there is something to save or copy.
      expect(within(benPanel).getByRole("button", { name: "Save link" })).toBeDisabled();
      expect(within(benPanel).getByRole("button", { name: "Copy link" })).toBeDisabled();
    });

    it("lists only the chosen artist while their panel is open, and everyone again after Done", async () => {
      const other = { ...provider, id: "prov-2", name: "Ben Cole", bookingSlug: null, bookingUrl: null, serviceIds: ["svc-shape"] };
      const panel = await openPanel([provider, other]);

      expect(screen.queryByRole("button", { name: "Open settings for Ben Cole" })).not.toBeInTheDocument();
      expect(screen.queryByLabelText("Ben Cole price")).not.toBeInTheDocument();
      expect(screen.getByLabelText("Ava Rivera price")).toBeInTheDocument();

      fireEvent.click(within(panel).getByRole("button", { name: "Done" }));
      expect(await screen.findByRole("button", { name: "Open settings for Ben Cole" })).toBeInTheDocument();
      expect(screen.getByLabelText("Ben Cole price")).toBeInTheDocument();
    });

    it("shows why a booking link couldn't be saved, such as one already taken", async () => {
      const panel = await openPanel();
      vi.spyOn(platformApi, "updateProvider").mockRejectedValue(new Error("That booking link is already taken. Try another."));
      fireEvent.change(within(panel).getByLabelText("Ava Rivera booking link"), { target: { value: "jordan" } });
      fireEvent.click(within(panel).getByRole("button", { name: "Save link" }));

      expect(await within(panel).findByText("That booking link is already taken. Try another.")).toBeInTheDocument();
    });

    it("blocks a malformed booking link before saving", async () => {
      const panel = await openPanel();
      const updateProvider = vi.spyOn(platformApi, "updateProvider").mockResolvedValue({} as any);
      fireEvent.change(within(panel).getByLabelText("Ava Rivera booking link"), { target: { value: "bad_link!" } });
      fireEvent.click(within(panel).getByRole("button", { name: "Save link" }));

      expect(await within(panel).findByText("Use letters, numbers and single hyphens only.")).toBeInTheDocument();
      expect(updateProvider).not.toHaveBeenCalled();
    });

    it("turns online booking on or off for the provider straight away", async () => {
      const panel = await openPanel();
      const updateProvider = vi.spyOn(platformApi, "updateProvider").mockResolvedValue({} as any);
      fireEvent.click(within(panel).getByRole("button", { name: "Ava Rivera bookable online toggle" }));
      await waitFor(() =>
        expect(updateProvider).toHaveBeenCalledWith("brow-beauty-lab", "prov-1", { isBookableOnline: false }),
      );
      expect(within(panel).getByText(/Applies to all of Ava's treatments/)).toBeInTheDocument();
    });

    it("has no separate remove link, and unticking the provider closes the panel and removes them", async () => {
      const panel = await openPanel();
      expect(within(panel).queryByRole("button", { name: /Remove from this treatment/ })).toBeNull();
      const updateProvider = vi.spyOn(platformApi, "updateProvider").mockResolvedValue({} as any);
      fireEvent.click(screen.getByRole("checkbox", { name: "Toggle Ava Rivera" }));
      await waitFor(() =>
        expect(updateProvider).toHaveBeenCalledWith("brow-beauty-lab", "prov-1", { serviceIds: [] }),
      );
      expect(screen.queryByRole("complementary", { name: "Ava Rivera settings" })).toBeNull();
    });

    it("shows what the storefront will display for this treatment", async () => {
      mockLoaders();
      const other = { ...provider, id: "prov-2", name: "Ben Cole", isBookableOnline: false, serviceIds: ["svc-shape"] };
      vi.spyOn(platformApi, "listProvidersAdmin").mockResolvedValue({ providers: [provider, other] } as any);
      render(<ServicesPage definition={definition} currentUser={ownerUser} />);
      await waitFor(() => expect(screen.getByText("Brow Shape")).toBeInTheDocument());
      fireEvent.click(screen.getByText("Brow Shape"));
      fireEvent.click(screen.getByRole("tab", { name: "Staff" }));
      expect(await screen.findByText(/1 of 2 bookable online/)).toBeInTheDocument();
      expect(screen.getByText("Calendar only")).toBeInTheDocument();
    });
  });

  it("denies access entirely when services.view is false", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={readOnlyUser} />);

    expect(
      screen.getByText(/You do not have permission to view the service catalog\./),
    ).toBeInTheDocument();
    expect(platformApi.getTenantBySlug).not.toHaveBeenCalled();
  });

  it("opens the Add category modal when + Add category is clicked", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /\+ Add category/ })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /\+ Add category/ }));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "Add category" })).toBeInTheDocument(),
    );
    expect(screen.getByRole("heading", { name: "Add category" })).toBeInTheDocument();
    expect(screen.getByPlaceholderText("e.g. Brows, Facials, Lamination")).toBeInTheDocument();
  });

  it("creates a category through the modal and closes it", async () => {
    mockLoaders();
    const createSpy = vi
      .spyOn(platformApi, "createServiceCategory")
      .mockResolvedValue({} as any);
    vi.spyOn(platformApi, "listServiceCategories").mockResolvedValue({
      categories: [...baseCategories, { id: "cat-new", tenantId: "tenant-1", name: "Lamination", sortOrder: 2, createdAt: "", updatedAt: "" }],
    } as any);

    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /\+ Add category/ })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /\+ Add category/ }));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "Add category" })).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByPlaceholderText("e.g. Brows, Facials, Lamination"), {
      target: { value: "Lamination" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create category" }));

    await waitFor(() => expect(createSpy).toHaveBeenCalledWith(
      "brow-beauty-lab",
      { name: "Lamination" },
    ));

    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Add category" })).toBeNull(),
    );
  });

  it("shows an error in the create modal when the name is empty", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /\+ Add category/ })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /\+ Add category/ }));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "Add category" })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Create category" }));

    await waitFor(() =>
      expect(screen.getByText("Enter a category name.")).toBeInTheDocument(),
    );
  });

  it("closes the create modal when Cancel is clicked", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /\+ Add category/ })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /\+ Add category/ }));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "Add category" })).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Add category" })).toBeNull(),
    );
  });

  it("opens the Rename modal when Rename is clicked on a category", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Brows")).toBeInTheDocument(),
    );

    // Rename lives in the category's "···" menu
    fireEvent.click(screen.getByRole("button", { name: "Brows actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Rename" }));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "Rename category" })).toBeInTheDocument(),
    );
    const dialog = screen.getByRole("dialog", { name: "Rename category" });
    const input = within(dialog).getByDisplayValue("Brows") as HTMLInputElement;
    expect(input).toBeInTheDocument();
  });

  it("renames a category through the modal", async () => {
    mockLoaders();
    const updateSpy = vi
      .spyOn(platformApi, "updateServiceCategory")
      .mockResolvedValue({} as any);
    // First load returns original categories; refresh after rename returns updated
    vi.spyOn(platformApi, "listServiceCategories")
      .mockResolvedValueOnce({ categories: baseCategories } as any)
      .mockResolvedValue({ categories: [{ ...baseCategories[0], name: "Brow Services" }, baseCategories[1]] } as any);

    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Brows")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Brows actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Rename" }));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "Rename category" })).toBeInTheDocument(),
    );

    const dialog = screen.getByRole("dialog", { name: "Rename category" });
    const input = within(dialog).getByDisplayValue("Brows");
    fireEvent.change(input, { target: { value: "Brow Services" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Rename" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledWith(
      "brow-beauty-lab",
      "cat-brows",
      { name: "Brow Services" },
    ));

    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Rename category" })).toBeNull(),
    );
  });

  it("opens the Delete confirmation modal when Delete is clicked", async () => {
    mockLoaders();
    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Brows")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Brows actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "Delete category" })).toBeInTheDocument(),
    );
    const dialog = screen.getByRole("dialog", { name: "Delete category" });
    expect(within(dialog).getByRole("heading", { name: "Delete category" })).toBeInTheDocument();
    expect(within(dialog).getByText(/nothing is deleted with the category/)).toBeInTheDocument();
    expect(within(dialog).getByRole("radio", { name: "Move them to" })).toBeChecked();
  });

  it("deletes a category through the confirmation modal", async () => {
    mockLoaders();
    const deleteSpy = vi
      .spyOn(platformApi, "deleteServiceCategory")
      .mockResolvedValue(undefined);
    vi.spyOn(platformApi, "listServiceCategories")
      .mockResolvedValueOnce({ categories: baseCategories } as any)
      .mockResolvedValue({ categories: [baseCategories[1]] } as any);
    vi.spyOn(platformApi, "listServices")
      .mockResolvedValueOnce({ services: baseServices } as any)
      .mockResolvedValue({ services: baseServices } as any);

    render(<ServicesPage definition={definition} currentUser={ownerUser} />);

    await waitFor(() =>
      expect(screen.getByText("Brows")).toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Brows actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));

    await waitFor(() =>
      expect(screen.getByRole("dialog", { name: "Delete category" })).toBeInTheDocument(),
    );

    const dialog = screen.getByRole("dialog", { name: "Delete category" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete category" }));

    // Its services move to the next category by default.
    await waitFor(() => expect(deleteSpy).toHaveBeenCalledWith(
      "brow-beauty-lab",
      "cat-brows",
      { moveToCategoryId: "cat-facials" },
    ));

    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Delete category" })).toBeNull(),
    );
  });
});
