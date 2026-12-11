"use client";

import * as React from "react";
import { LoginForm } from "@/features/auth/LoginForm";
import { AuthShowcasePanel, MobileAuthHeroBanner } from "@/features/auth/AuthShowcasePanel";
import type { AuthVisualMode } from "@/features/auth/Kulakan3DScene";
import { LoadingState } from "@/components/feedback/StateViews";

export interface AuthExperienceProps {
  initialMode?: "login" | "register";
}

/**
 * Interactive split-screen Sign In & Sign Up shell synchronizing the live Three.js
 * 3D showcase on the left with the authentication / 2-step registration card on the right.
 */
export function AuthExperience({ initialMode = "login" }: AuthExperienceProps) {
  const [visualMode, setVisualMode] = React.useState<AuthVisualMode>(initialMode);
  const [isRedirecting, setIsRedirecting] = React.useState(false);

  return (
    <div className="grid w-full grid-cols-1 items-center gap-6 lg:grid-cols-12 lg:gap-8">
      <AuthShowcasePanel mode={visualMode} paused={isRedirecting} />

      <div className="animate-card-enter stagger-1 flex w-full flex-col items-center justify-center lg:col-span-6 xl:col-span-5">
        <MobileAuthHeroBanner mode={visualMode} />
        <React.Suspense
          fallback={
            <LoadingState
              title="Memuat halaman autentikasi..."
              description="Mohon tunggu sebentar."
              className="w-full max-w-lg"
            />
          }
        >
          <LoginForm
            initialMode={initialMode}
            onModeChange={setVisualMode}
            onRedirectingChange={setIsRedirecting}
          />
        </React.Suspense>
      </div>
    </div>
  );
}
