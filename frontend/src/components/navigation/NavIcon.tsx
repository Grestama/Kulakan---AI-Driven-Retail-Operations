import {
  Boxes,
  Clock,
  FileBarChart2,
  LayoutDashboard,
  Package,
  PackageCheck,
  Receipt,
  ScanLine,
  Settings,
  ShieldCheck,
  ShoppingBag,
  Store,
  UserCircle2,
  UserCog,
  Users,
} from "lucide-react";
import type { NavIconKey } from "@/lib/permissions/rbac";

const ICON_MAP = {
  dashboard: LayoutDashboard,
  pos: ShoppingBag,
  products: Package,
  inventory: Boxes,
  consignment: PackageCheck,
  suppliers: Users,
  ocr: ScanLine,
  reports: FileBarChart2,
  settings: Settings,
  team: UserCog,
  shifts: Clock,
  transactions: Receipt,
  account: UserCircle2,
  supplier_portal: Store,
  platform: ShieldCheck,
} as const;

export function NavIcon({
  icon,
  className = "h-5 w-5",
}: {
  icon: NavIconKey;
  className?: string;
}) {
  const Icon = ICON_MAP[icon];
  return <Icon className={className} aria-hidden="true" />;
}
