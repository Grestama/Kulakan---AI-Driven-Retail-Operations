"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Layers } from "lucide-react";
import { useAuth } from "@/features/auth/AuthProvider";
import { hasPermission } from "@/lib/permissions/rbac";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  PageHeader,
  type BreadcrumbItem,
} from "@/components/ui";
import { UserRoleBadge } from "@/components/shared/BusinessComponents";
import type { Permission } from "@/types/auth";

export interface ModuleSubLink {
  label: string;
  href: string;
  requiredPermission?: Permission;
}

export interface ModuleFoundationViewProps {
  title: string;
  description: string;
  breadcrumbs: BreadcrumbItem[];
  prdReference: string;
  plannedCapabilities: string[];
  connectedEndpoints: string[];
  subLinks?: ModuleSubLink[];
}

/**
 * Structured Phase 13 module route foundation view.
 *
 * Intentionally displays NO fabricated/mock operational figures (sales, stock, profits);
 * full business workflows & live domain screens are built in Phase 14 on top of this shell.
 */
export function ModuleFoundationView({
  title,
  description,
  breadcrumbs,
  prdReference,
  plannedCapabilities,
  connectedEndpoints,
  subLinks,
}: ModuleFoundationViewProps) {
  const { user } = useAuth();
  const visibleSubLinks = (subLinks ?? []).filter(
    (link) => !link.requiredPermission || hasPermission(user, link.requiredPermission),
  );

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={title}
        description={description}
        breadcrumbs={breadcrumbs}
        badge={<Badge tone="info">{prdReference}</Badge>}
        actions={
          visibleSubLinks.length > 0 ? (
            <div className="flex flex-wrap gap-2">
              {visibleSubLinks.map((sub) => (
                <Link key={sub.href} href={sub.href}>
                  <Button
                    variant="outline"
                    size="sm"
                    rightIcon={<ArrowRight className="h-4 w-4" />}
                  >
                    {sub.label}
                  </Button>
                </Link>
              ))}
            </div>
          ) : undefined
        }
      />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle>Fondasi Modul Siap untuk Phase 14</CardTitle>
              <Badge tone="neutral">Route Shell</Badge>
            </div>
            <CardDescription>
              Kerangka rute, proteksi RBAC, tata letak responsif, dan sistem desain telah aktif.
              Alur bisnis dan data operasional penuh akan dihubungkan pada Phase 14 tanpa
              menampilkan angka dummy.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <p className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-text-muted">
              Cakupan Fungsional Terjadwal (Phase 14)
            </p>
            <ul className="flex flex-col gap-2">
              {plannedCapabilities.map((item) => (
                <li
                  key={item}
                  className="flex items-start gap-2.5 text-sm text-text-primary"
                >
                  <CheckCircle2
                    className="mt-0.5 h-4 w-4 shrink-0 text-primary"
                    aria-hidden="true"
                  />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle>Integrasi Backend & Hak Akses Aktif</CardTitle>
              {user ? <UserRoleBadge role={user.role} /> : null}
            </div>
            <CardDescription>
              Endpoint FastAPI Phase 1–12 telah tersedia dan terhubung melalui centralized API
              client dengan autentikasi Bearer + CSRF.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <p className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-text-muted">
              Kontrak Endpoint Backend Tersedia
            </p>
            <ul className="flex flex-col gap-2">
              {connectedEndpoints.map((endpoint) => (
                <li
                  key={endpoint}
                  className="flex items-center gap-2 rounded-lg border border-border bg-surface-subtle px-3 py-2 font-mono text-xs text-text-primary"
                >
                  <Layers className="h-3.5 w-3.5 shrink-0 text-text-muted" aria-hidden="true" />
                  <span className="truncate">{endpoint}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
