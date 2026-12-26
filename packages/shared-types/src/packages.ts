import type { ISODateString, UUID } from "./common";

export type ServiceGroup = {
  id: UUID;
  name: string;
  serviceIds: UUID[];
  serviceNames: string[];
};

export type ServiceGroupList = { items: ServiceGroup[] };

export type CreateServiceGroupRequest = { name: string; serviceIds: UUID[] };

export type UpdateServiceGroupRequest = {
  name?: string;
  serviceIds?: UUID[];
  /** Stops the group being used in new packages; credits that already point at it keep working. */
  archived?: boolean;
};

export type PackageStatus = "draft" | "selling" | "stopped";

export type PackageItemInput = {
  serviceGroupId: UUID;
  quantity: number;
  /** Add-ons the credit covers at no charge. */
  includedAddOnIds?: UUID[];
};

export type PackageItem = {
  id: UUID;
  serviceGroupId: UUID;
  serviceGroupName: string;
  quantity: number;
  includedAddOnIds: UUID[];
};

export type PackageVersion = {
  id: UUID;
  versionNumber: number;
  priceCents: number;
  compareAtPriceCents?: number | null;
  /** Months the credits last after purchase; null = never expire. */
  expiryMonths?: number | null;
  depositWaived: boolean;
  cardRequired: boolean;
  minDaysBetween?: number | null;
  sellFrom?: ISODateString | null;
  sellUntil?: ISODateString | null;
  linkOnly: boolean;
  perClientLimit?: number | null;
  /** Set once anyone has bought this version; after that, changes make a new version. */
  frozenAt?: ISODateString | null;
  items: PackageItem[];
};

export type Package = {
  id: UUID;
  name: string;
  description?: string | null;
  status: PackageStatus;
  currentVersion: PackageVersion;
  createdAt: ISODateString;
  updatedAt: ISODateString;
};

export type PackageList = { items: Package[] };

export type CreatePackageRequest = {
  name: string;
  description?: string | null;
  priceCents: number;
  compareAtPriceCents?: number | null;
  expiryMonths?: number | null;
  depositWaived?: boolean;
  cardRequired?: boolean;
  minDaysBetween?: number | null;
  sellFrom?: ISODateString | null;
  sellUntil?: ISODateString | null;
  linkOnly?: boolean;
  perClientLimit?: number | null;
  items: PackageItemInput[];
};

/** Only the fields sent are changed. */
export type UpdatePackageRequest = Partial<CreatePackageRequest>;

export type UpdatePackageResponse = Package & {
  /** True when the edit created a new version because the previous one had already been bought. */
  newVersionCreated: boolean;
};

export type SetPackageStatusRequest = { status: "selling" | "stopped" };

export type CreditLine = {
  itemId: UUID;
  serviceGroupId: UUID;
  serviceGroupName: string;
  includedAddOnIds: UUID[];
  total: number;
  /** Credits still available in the ledger. */
  remaining: number;
  reserved: number;
  used: number;
};

export type CustomerPackageStatus = "active" | "used_up" | "expired" | "voided";

export type CustomerPackage = {
  id: UUID;
  packageId: UUID;
  packageName: string;
  versionNumber: number;
  purchasedAt: ISODateString;
  expiresAt?: ISODateString | null;
  source: string;
  isTest: boolean;
  paymentId?: UUID | null;
  status: CustomerPackageStatus;
  lines: CreditLine[];
};

export type CustomerPackageList = { items: CustomerPackage[] };

export type PackageSalePaymentMethod = "cash" | "external_pos" | "manual";

export type SellPackageRequest = {
  packageId: UUID;
  paymentMethod: PackageSalePaymentMethod;
  externalReference?: string | null;
  isTest?: boolean;
};

export type VoidCustomerPackageRequest = { reason: string };
