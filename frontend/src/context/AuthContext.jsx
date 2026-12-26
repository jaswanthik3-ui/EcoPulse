import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import {
  clearStoredToken,
  createWorkspace as createWorkspaceApi,
  fetchCurrentUser,
  fetchWorkspaces,
  getStoredToken,
  loginUser,
  registerUser,
  setStoredToken,
  switchWorkspace as switchWorkspaceApi,
  updateAccountType as updateAccountTypeApi,
} from '../api/client.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => getStoredToken());
  const [user, setUser] = useState(null);
  const [workspaces, setWorkspaces] = useState([]);
  const [authLoading, setAuthLoading] = useState(() => Boolean(getStoredToken()));

  const refreshWorkspaces = useCallback(async () => {
    try {
      const res = await fetchWorkspaces();
      setWorkspaces(Array.isArray(res?.workspaces) ? res.workspaces : []);
    } catch {
      setWorkspaces([]);
    }
  }, []);

  const logout = useCallback(() => {
    clearStoredToken();
    setToken(null);
    setUser(null);
    setWorkspaces([]);
  }, []);

  useEffect(() => {
    const existingToken = getStoredToken();
    if (!existingToken) {
      setAuthLoading(false);
      return;
    }

    let cancelled = false;
    setAuthLoading(true);
    fetchCurrentUser()
      .then((profile) => {
        if (!cancelled) {
          setUser(profile);
          setToken(existingToken);
        }
      })
      .catch(() => {
        if (!cancelled) {
          clearStoredToken();
          setToken(null);
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setAuthLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async ({ email, password }) => {
    const data = await loginUser({ email, password });
    setStoredToken(data.access_token);
    setToken(data.access_token);
    setUser(data.user);
    return data.user;
  }, []);

  const register = useCallback(async ({ name, email, password, account_type = 'household' }) => {
    const data = await registerUser({ name, email, password, account_type });
    setStoredToken(data.access_token);
    setToken(data.access_token);
    setUser(data.user);
    return data.user;
  }, []);

  const switchAccountType = useCallback(async (accountType) => {
    const updated = await updateAccountTypeApi(accountType);
    setUser(updated);
    return updated;
  }, []);

  const createWorkspace = useCallback(async (accountType, label) => {
    await createWorkspaceApi({ account_type: accountType, label });
    await refreshWorkspaces();
  }, [refreshWorkspaces]);

  const switchWorkspace = useCallback(async (workspaceId) => {
    await switchWorkspaceApi(workspaceId);
    const profile = await fetchCurrentUser();
    setUser(profile);
    await refreshWorkspaces();
    return profile;
  }, [refreshWorkspaces]);

  useEffect(() => {
    if (user && token) {
      refreshWorkspaces();
    }
  }, [user?.id, token, refreshWorkspaces]);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        workspaces,
        authLoading,
        isAuthenticated: Boolean(user && token),
        login,
        register,
        switchAccountType,
        refreshWorkspaces,
        createWorkspace,
        switchWorkspace,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
