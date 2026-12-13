'use client';

import React, { createContext, useContext, useEffect, useState, useCallback, useRef } from 'react';
import { useUser, useClerk } from '@clerk/nextjs';
import { apiClient, clearAuthCookies, getClerkToken } from '@/lib/api-client';

export interface StudentProfileData {
  student_code?: string;
  target_exam?: string;
  target_year?: number | string;
  bio?: string;
  [key: string]: unknown;
}

export interface AuthUser {
  id: string;
  email: string;
  username: string;
  full_name?: string;
  first_name?: string;
  last_name?: string;
  role: string;
  phone?: string | null;
  phone_number?: string | null;
  is_verified?: boolean;
  is_email_verified?: boolean;
  is_phone_verified?: boolean;
  is_admin?: boolean;
  student_profile?: StudentProfileData | null;
  [key: string]: unknown;
}

interface CurrentUserResponse {
  authenticated: boolean;
  user: AuthUser | null;
  logged_out_reason?: string;
  message?: string;
}

interface AuthContextValue {
  user: AuthUser | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  refresh: () => Promise<AuthUser | null>;
  logout: () => Promise<void>;
  setUser: React.Dispatch<React.SetStateAction<AuthUser | null>>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const { user: clerkUser, isLoaded: clerkLoaded } = useUser();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const inFlightFetchRef = useRef<Promise<AuthUser | null> | null>(null);
  const isMountedRef = useRef(true);

  const fetchUser = useCallback(async (): Promise<AuthUser | null> => {
    if (inFlightFetchRef.current) {
      return inFlightFetchRef.current;
    }

    const promise = (async () => {
      try {
        // If Clerk user is loaded on window, wait briefly for getToken() to become ready
        if (typeof window !== 'undefined') {
          const clerkObj = (window as unknown as { Clerk?: { user?: unknown } }).Clerk;
          if (clerkObj?.user) {
            for (let attempt = 0; attempt < 3; attempt++) {
              const tok = await getClerkToken();
              if (tok) break;
              await new Promise((r) => setTimeout(r, 150));
            }
          }
        }

        const res = await apiClient.get<CurrentUserResponse>('/auth/me/');
        if (!isMountedRef.current) return null;
        if (res && res.authenticated && res.user) {
          setUser(res.user);
          return res.user;
        } else {
          setUser(null);
          clearAuthCookies();
          if (
            res?.logged_out_reason === 'signed_in_elsewhere' &&
            typeof window !== 'undefined' &&
            !window.location.pathname.startsWith('/sign-in')
          ) {
            window.location.href = '/sign-in?reason=signed_in_elsewhere';
          }
          return null;
        }
      } catch {
        if (isMountedRef.current) {
          setUser(null);
          clearAuthCookies();
        }
        return null;
      } finally {
        inFlightFetchRef.current = null;
        if (isMountedRef.current) {
          setIsLoading(false);
        }
      }
    })();

    inFlightFetchRef.current = promise;
    return promise;
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    fetchUser();
    return () => {
      isMountedRef.current = false;
    };
  }, [fetchUser]);

  const { signOut } = useClerk();

  useEffect(() => {
    if (clerkLoaded) {
      if (!clerkUser) {
        const hasDjangoSession =
          typeof document !== 'undefined' &&
          document.cookie.split(';').some((c) => {
            const trimmed = c.trim();
            return trimmed.startsWith('auth_session=') || trimmed.startsWith('sessionid=');
          });

        if (!hasDjangoSession) {
          setUser(null);
          clearAuthCookies();
          setIsLoading(false);
        } else {
          fetchUser();
        }
      } else {
        fetchUser();
      }
    }
  }, [fetchUser, clerkLoaded, clerkUser]);

  const logout = useCallback(async () => {
    try {
      clearAuthCookies();
      await apiClient.logout();
    } catch {
      // Ignored
    } finally {
      setUser(null);
      // End the Clerk session and land on the public home page
      await signOut({ redirectUrl: '/' });
    }
  }, [signOut]);

  const value: AuthContextValue = {
    user,
    isLoading,
    isAuthenticated: Boolean(user),
    refresh: fetchUser,
    logout,
    setUser,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
