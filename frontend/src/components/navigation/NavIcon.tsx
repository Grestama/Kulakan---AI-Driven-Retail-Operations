import {
  Boxes,
  FileBarChart2,
  LayoutDashboard,
  Package,
  PackageCheck,
  ScanLine,
  Settings,
  ShieldCheck,
  ShoppingBag,
  Store,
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
