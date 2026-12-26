import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';
export const TOKEN_STORAGE_KEY = 'ecopulse_access_token';

export function getStoredToken() {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    }
  } catch {
    // Ignore storage quota or private-mode errors.
  }
}

export function clearStoredToken() {
  try {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors.
  }
}

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000,
});

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers = config.headers || {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

export async function fetchHealthStatus() {
  const response = await apiClient.get('/health');
  return response.data;
}

export async function registerUser(payload) {
  const response = await apiClient.post('/auth/register', payload);
  return response.data;
}

export async function loginUser(payload) {
  const response = await apiClient.post('/auth/login', payload);
  return response.data;
}

export async function fetchCurrentUser() {
  const response = await apiClient.get('/auth/me');
  return response.data;
}

export async function calculateCarbonFootprint(payload) {
  const response = await apiClient.post('/carbon/calculate', payload);
  return response.data;
}

export async function createUsageRecord(payload) {
  const response = await apiClient.post('/usage', payload);
  return response.data;
}

export async function fetchUsageHistory(params = {}) {
  const response = await apiClient.get('/usage', { params });
  return response.data;
}

export async function updateUsageRecord(recordId, payload) {
  const response = await apiClient.put(`/usage/${recordId}`, payload);
  return response.data;
}

export async function deleteUsageRecord(recordId) {
  const response = await apiClient.delete(`/usage/${recordId}`);
  return response.data;
}

export async function askChatbot(question, topK = 4) {
  const response = await apiClient.post('/chat/ask', {
    question,
    top_k: topK,
  });
  return response.data;
}

export async function fetchChatSources() {
  const response = await apiClient.get('/chat/sources');
  return response.data;
}

export async function generateRecommendations() {
  const response = await apiClient.post('/recommendations/generate');
  return response.data;
}

export async function fetchRecommendations(params = {}) {
  const response = await apiClient.get('/recommendations', { params });
  return response.data;
}

export async function fetchLatestRecommendations() {
  const response = await apiClient.get('/recommendations/latest');
  return response.data;
}

export async function fetchGoals(params = {}) {
  const response = await apiClient.get('/goals', { params });
  return response.data;
}

export async function fetchGoal(goalId) {
  const response = await apiClient.get(`/goals/${goalId}`);
  return response.data;
}

export async function createGoal(payload) {
  const response = await apiClient.post('/goals', payload);
  return response.data;
}

export async function updateGoal(goalId, payload) {
  const response = await apiClient.put(`/goals/${goalId}`, payload);
  return response.data;
}

export async function updateGoalProgress(goalId, currentProgress) {
  const response = await apiClient.patch(`/goals/${goalId}/progress`, {
    current_progress: currentProgress,
  });
  return response.data;
}

export async function deleteGoal(goalId) {
  const response = await apiClient.delete(`/goals/${goalId}`);
  return response.data;
}

export async function fetchAnalytics(params = {}) {
  const response = await apiClient.get('/analytics', { params });
  return response.data;
}

export async function fetchAnalyticsAIInsights(payload = {}) {
  const response = await apiClient.post('/analytics/ai-insights', payload);
  return response.data;
}

export async function generatePdfReport(payload = {}) {
  const response = await apiClient.post('/reports/generate', payload, {
    responseType: 'blob',
  });
  return response;
}

export async function exportUsageCsv(payload = {}) {
  const response = await apiClient.post('/reports/export-csv', payload, {
    responseType: 'blob',
  });
  return response;
}

export async function fetchReportHistory() {
  const response = await apiClient.get('/reports/history');
  return response.data;
}

export async function fetchSustainabilityScore() {
  const response = await apiClient.get('/score');
  return response.data;
}

export async function fetchPredictions(horizon = 7) {
  const response = await apiClient.get('/predictions', { params: { horizon } });
  return response.data;
}

export async function fetchAnomalies() {
  const response = await apiClient.get('/anomalies');
  return response.data;
}

export async function acknowledgeAnomaly(anomalyId) {
  const response = await apiClient.post(`/anomalies/${anomalyId}/acknowledge`);
  return response.data;
}

export async function importDataset(payload) {
  const response = await apiClient.post('/datasets/import', payload);
  return response.data;
}

export async function fetchDatasets() {
  const response = await apiClient.get('/datasets');
  return response.data;
}

export async function fetchDatasetAnalysis(datasetId) {
  const response = await apiClient.get(`/datasets/${datasetId}/analysis`);
  return response.data;
}

export async function generateDatasetRecommendations(datasetId) {
  const response = await apiClient.post(`/datasets/${datasetId}/recommendations`);
  return response.data;
}

export async function exportDatasetPdf(datasetId) {
  const response = await apiClient.get(`/datasets/${datasetId}/export-pdf`, { responseType: 'blob' });
  return response;
}

export async function exportDatasetExcel(datasetId) {
  const response = await apiClient.get(`/datasets/${datasetId}/export-excel`, { responseType: 'blob' });
  return response;
}

export async function fetchNotifications() {
  const response = await apiClient.get('/notifications');
  return response.data;
}

export async function markNotificationRead(notificationId) {
  const response = await apiClient.post(`/notifications/${notificationId}/read`);
  return response.data;
}

export async function markAllNotificationsRead(notificationIds) {
  const response = await apiClient.post('/notifications/read-all', {
    notification_ids: notificationIds,
  });
  return response.data;
}

export async function fetchAchievements() {
  const response = await apiClient.get('/achievements');
  return response.data;
}

export async function fetchKnowledgeHub() {
  const response = await apiClient.get('/knowledge');
  return response.data;
}

export async function fetchUserPreferences() {
  const response = await apiClient.get('/settings/preferences');
  return response.data;
}

export async function updateUserPreferences(payload) {
  const response = await apiClient.put('/settings/preferences', payload);
  return response.data;
}

// --- Dual-Mode Organization & Household APIs ---

export async function updateAccountType(accountType) {
  const response = await apiClient.put('/auth/account-type', { account_type: accountType });
  return response.data;
}

export async function fetchEmissionFactors() {
  const response = await apiClient.get('/emission-factors');
  return response.data;
}

export async function fetchMyOrganization() {
  const response = await apiClient.get('/organizations/me');
  return response.data;
}

export async function saveOrganizationProfile(payload) {
  const response = await apiClient.post('/organizations', payload);
  return response.data;
}

export async function fetchOrganizationThreshold() {
  const response = await apiClient.get('/organizations/threshold');
  return response.data;
}

export async function updateOrganizationThreshold(payload) {
  const response = await apiClient.put('/organizations/threshold', payload);
  return response.data;
}

export async function uploadOrganizationReport(file, meta = {}) {
  const formData = new FormData();
  formData.append('file', file);
  const period = typeof meta === 'string' ? meta : meta.reporting_period;
  if (period) formData.append('reporting_period', period);
  if (meta && typeof meta === 'object') {
    if (meta.reporting_frequency) formData.append('reporting_frequency', meta.reporting_frequency);
    if (meta.start_date) formData.append('start_date', meta.start_date);
    if (meta.end_date) formData.append('end_date', meta.end_date);
    if (meta.document_role) formData.append('document_role', meta.document_role);
  }
  const response = await apiClient.post('/organizations/upload-report', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return response.data;
}

export async function addOrganizationMember(email, role = 'member') {
  const response = await apiClient.post('/organizations/members', { email, role });
  return response.data;
}

export async function removeOrganizationMember(email) {
  const response = await apiClient.delete(`/organizations/members/${encodeURIComponent(email)}`);
  return response.data;
}

export async function fetchOrganizationReports() {
  const response = await apiClient.get('/organizations/reports');
  return response.data;
}

export async function fetchOrganizationEmissions(groupBy = 'monthly') {
  const response = await apiClient.get('/organizations/emissions', { params: { group_by: groupBy } });
  return response.data;
}

export async function fetchHouseholdProfile() {
  const response = await apiClient.get('/household/profile');
  return response.data;
}

export async function saveHouseholdProfile(payload) {
  const response = await apiClient.post('/household/profile', payload);
  return response.data;
}

export async function uploadHouseholdBill(file, meta = {}) {
  const formData = new FormData();
  formData.append('file', file);
  const period = typeof meta === 'string' ? meta : meta.reporting_period;
  if (period) formData.append('reporting_period', period);
  if (meta && typeof meta === 'object') {
    if (meta.reporting_frequency) formData.append('reporting_frequency', meta.reporting_frequency);
    if (meta.start_date) formData.append('start_date', meta.start_date);
    if (meta.end_date) formData.append('end_date', meta.end_date);
  }
  const response = await apiClient.post('/household/upload-bill', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return response.data;
}

export async function submitManualHouseholdEntry(payload) {
  const response = await apiClient.post('/household/manual-entry', payload);
  return response.data;
}

export async function fetchDocumentDetail(documentId) {
  const response = await apiClient.get(`/documents/${documentId}`);
  return response.data;
}

export async function generateDocumentRecommendations(documentId) {
  const response = await apiClient.post(`/documents/${documentId}/recommendations`);
  return response.data;
}

export async function exportSingleDocumentPdf(documentId) {
  const response = await apiClient.get(`/documents/${documentId}/export-pdf`, { responseType: 'blob' });
  return response;
}

export async function exportSingleDocumentExcel(documentId) {
  const response = await apiClient.get(`/documents/${documentId}/export-excel`, { responseType: 'blob' });
  return response;
}

export async function fetchWorkspaces() {
  const response = await apiClient.get('/workspaces');
  return response.data;
}

export async function createWorkspace(payload) {
  const response = await apiClient.post('/workspaces', payload);
  return response.data;
}

export async function switchWorkspace(workspaceId) {
  const response = await apiClient.put('/workspaces/switch', { workspace_id: workspaceId });
  return response.data;
}

export async function fetchHouseholdBills() {
  const response = await apiClient.get('/household/bills');
  return response.data;
}

export async function fetchHouseholdEmissions(groupBy = 'monthly') {
  const response = await apiClient.get('/household/emissions', { params: { group_by: groupBy } });
  return response.data;
}

export async function confirmUploadedDocument(documentId, payload) {
  const response = await apiClient.post(`/documents/${documentId}/confirm`, payload);
  return response.data;
}

export async function fetchSharedEmissionsHistory(groupBy = 'monthly') {
  const response = await apiClient.get('/emissions/history', { params: { group_by: groupBy } });
  return response.data;
}

export async function exportAccountExcel() {
  const response = await apiClient.get('/reports/export-excel', { responseType: 'blob' });
  return response;
}

export async function generateAccountPdf() {
  const response = await apiClient.post('/reports/generate-account-pdf', {}, { responseType: 'blob' });
  return response;
}

export default apiClient;
