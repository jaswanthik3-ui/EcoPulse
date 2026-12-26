import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App.jsx';
import * as client from './api/client.js';

const MOCK_USER = {
  id: 'user-mongo-id-1',
  name: 'Alice Green',
  email: 'alice@example.com',
  created_at: '2026-12-23T08:00:00Z',
};

const EMPTY_HISTORY = {
  records: [],
  total_count: 0,
  summary: {
    total_electricity: 0,
    total_water: 0,
    total_fuel: 0,
    total_plastic_kg: 0,
    total_food_waste_kg: 0,
    total_emissions: 0,
    unit: 'kg CO2e',
  },
};

const EMPTY_ANALYTICS = {
  range_key: '30d',
  start_date: '2026-11-25',
  end_date: '2026-12-24',
  period_days: 30,
  kpis: {
    total_carbon_footprint: 0,
    average_daily_emissions: 0,
    total_electricity: 0,
    total_water: 0,
    total_fuel: 0,
    carbon_reduction_percentage: null,
    record_count: 0,
    active_days: 0,
    unit: 'kg CO2e',
  },
  daily_trend: [],
  source_breakdown: [
    { source: 'electricity', label: 'Electricity', emissions: 0, percentage: 0 },
    { source: 'water', label: 'Water', emissions: 0, percentage: 0 },
    { source: 'fuel', label: 'Fuel', emissions: 0, percentage: 0 },
  ],
  weekly_comparison: [],
  monthly_comparison: [],
  insights: {
    highest_emission_source: null,
    highest_emission_share: 0,
    highest_consumption_day: null,
    average_daily_emissions: 0,
    period_comparison: {
      previous_start_date: '2026-10-26',
      previous_end_date: '2026-11-24',
      previous_total_emissions: 0,
      previous_avg_daily_emissions: 0,
      change_percentage: null,
      reduction_percentage: null,
    },
    resource_trends: [],
    reduction_opportunities: [],
  },
};

function setAuthenticatedSession() {
  localStorage.setItem(client.TOKEN_STORAGE_KEY, 'mock-jwt-token');
  vi.spyOn(client, 'fetchCurrentUser').mockResolvedValue(MOCK_USER);
}

describe('EcoPulse App', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
    vi.spyOn(client, 'fetchHealthStatus').mockResolvedValue({
      status: 'ok',
      service: 'AI Sustainability Action Planner API',
      version: '0.1.0',
      environment: 'development',
      database: 'connected',
    });
    vi.spyOn(client, 'fetchUsageHistory').mockResolvedValue(EMPTY_HISTORY);
    vi.spyOn(client, 'fetchRecommendations').mockResolvedValue({ items: [], total_count: 0 });
    vi.spyOn(client, 'fetchLatestRecommendations').mockRejectedValue({ response: { status: 404 } });
    vi.spyOn(client, 'fetchGoals').mockResolvedValue({
      goals: [],
      summary: {
        total_goals: 0,
        active_goals: 0,
        completed_goals: 0,
        overdue_goals: 0,
        overall_completion_percentage: 0,
      },
      target_suggestions: [],
    });
    vi.spyOn(client, 'fetchChatSources').mockResolvedValue({
      documents: ['electricity_efficiency.md'],
      total_chunks: 4,
      embedding_model: 'sentence-transformers/all-MiniLM-L6-v2',
      index_ready: true,
    });
    vi.spyOn(client, 'fetchAnalytics').mockResolvedValue(EMPTY_ANALYTICS);
    vi.spyOn(client, 'fetchSustainabilityScore').mockResolvedValue({
      score: null,
      improvement_percentage: null,
      methodology: 'Log usage to calculate score',
    });
    vi.spyOn(client, 'fetchNotifications').mockResolvedValue({
      notifications: [],
      total_count: 0,
      unread_count: 0,
    });
    vi.spyOn(client, 'fetchReportHistory').mockResolvedValue({ reports: [] });
    vi.spyOn(client, 'fetchDatasets').mockResolvedValue({ imports: [], quality: null });
    vi.spyOn(client, 'fetchPredictions').mockResolvedValue({
      sufficient_data: false,
      horizon_days: 7,
      historical_days: 0,
      minimum_required_days: 3,
      message: 'Need at least 3 days of records.',
      forecast: [],
      history: [],
    });
    vi.spyOn(client, 'fetchAnomalies').mockResolvedValue({ anomalies: [], total_count: 0, unacknowledged_count: 0 });
    vi.spyOn(client, 'fetchAchievements').mockResolvedValue({ challenges: [], badges: [], earned_count: 0, impact: { has_baseline: false } });
    vi.spyOn(client, 'fetchKnowledgeHub').mockResolvedValue({ articles: [], quick_facts: [], quizzes: [] });
    vi.spyOn(client, 'fetchHouseholdEmissions').mockResolvedValue({
      account_type: 'household',
      household_profile: null,
      latest: null,
      previous: null,
      comparison: { available: false, message: 'Not enough historical data for comparison.' },
      series: [],
      history: [],
      total_calculations: 0,
    });
    vi.spyOn(client, 'fetchOrganizationEmissions').mockResolvedValue({
      account_type: 'organization',
      organization: null,
      latest: null,
      previous: null,
      comparison: { available: false, message: 'Not enough historical data for comparison.' },
      series: [],
      history: [],
      total_calculations: 0,
    });
    vi.spyOn(client, 'fetchOrganizationReports').mockResolvedValue({ documents: [] });
    vi.spyOn(client, 'fetchMyOrganization').mockResolvedValue({ organization: null });
    vi.spyOn(client, 'fetchUserPreferences').mockResolvedValue({
      name: 'Alice Green',
      email: 'alice@example.com',
      email_alerts: true,
      anomaly_alerts: true,
      goal_reminders: true,
      monthly_report_digest: false,
      electricity_unit: 'kWh',
      water_unit: 'L',
      fuel_unit: 'L',
    });
    vi.spyOn(client, 'fetchHouseholdBills').mockResolvedValue({ documents: [] });
    vi.spyOn(client, 'fetchWorkspaces').mockResolvedValue({ workspaces: [] });
    vi.spyOn(client, 'fetchSharedEmissionsHistory').mockResolvedValue({ history: [], series: [] });
  });

  it('shows EcoPulse login page when unauthenticated and allows signing in', async () => {
    const user = userEvent.setup();
    const loginSpy = vi.spyOn(client, 'loginUser').mockResolvedValueOnce({
      access_token: 'new-jwt-token',
      token_type: 'bearer',
      user: MOCK_USER,
    });

    render(<App />);
    expect(screen.getByRole('heading', { name: /Welcome back/i })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Email Address/i), 'alice@example.com');
    await user.type(screen.getByLabelText(/^Password$/i), 'StrongPassword123!');
    await user.click(screen.getAllByRole('button', { name: /^Sign In$/i }).find((b) => b.type === 'submit'));

    await waitFor(() => {
      expect(loginSpy).toHaveBeenCalledWith({ email: 'alice@example.com', password: 'StrongPassword123!' });
    });
    await waitFor(() => {
      expect(screen.getByTestId('sidebar-user-name')).toHaveTextContent('Alice Green');
    });
  });

  it('renders simplified Household Dashboard with benchmark status, nav groups, and voice assistant fallback', async () => {
    const user = userEvent.setup();
    setAuthenticatedSession();
    vi.spyOn(client, 'fetchHouseholdEmissions').mockResolvedValueOnce({
      account_type: 'household',
      household_profile: { location: 'Chennai', members_count: 3, house_type: '2BHK' },
      latest: {
        reporting_period: '2026-10',
        total_emissions_kg: 146.2,
        electricity_emissions_kg: 143.2,
        water_emissions_kg: 3.0,
        fuel_emissions_kg: null,
        electricity_kwh: 200,
        water_litres: 10000,
        fuel_litres: null,
        benchmark_status: 'Insufficient Benchmark Data',
      },
      comparison: { available: false, message: 'Not enough historical data for comparison.' },
      series: [{ period: '2026-10', total_emissions_kg: 146.2 }],
      history: [],
      total_calculations: 1,
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText(/Hello, Alice!/i)).toBeInTheDocument();
    });
    expect(screen.getByTestId('household-benchmark-status')).toHaveTextContent('Insufficient Benchmark Data');
    expect(screen.getByText(/Monthly Household Emissions Trend/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Dataset Import/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /AI Predictions/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Knowledge Hub/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Challenges & Rewards/i })).toBeInTheDocument();

    // Verify Voice Assistant fallback & mic control in jsdom (no Web Speech API)
    await user.click(screen.getByRole('button', { name: /^AI Sustainability Assistant$/i }));
    await waitFor(() => {
      expect(screen.getByTestId('chat-mic-btn')).toBeInTheDocument();
      expect(screen.getByTestId('voice-unsupported-notice')).toBeInTheDocument();
    });
  });

  it('records daily consumption including plastic & food waste in My Consumption', async () => {
    const user = userEvent.setup();
    setAuthenticatedSession();
    const createSpy = vi.spyOn(client, 'createUsageRecord').mockResolvedValueOnce({
      id: 'rec-1',
      user_id: MOCK_USER.id,
      date: '2026-12-24',
      electricity: 10,
      water: 100,
      fuel: 2,
      fuel_type: 'petrol',
      plastic_kg: 0.2,
      food_waste_kg: 0.3,
      notes: 'Cloth bag',
      emissions: {
        electricity_emissions: 7.16,
        water_emissions: 0.03,
        fuel_emissions: 4.62,
        total_emissions: 11.81,
        unit: 'kg CO2e',
      },
      created_at: '2026-12-24T09:00:00Z',
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText(/API Connected/i)).toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: /^My Consumption$/i }));
    await user.type(screen.getByLabelText(/Electricity \(kWh\)/i), '10');
    await user.type(screen.getByLabelText(/Water \(Litres\)/i), '100');
    await user.type(screen.getByLabelText(/Fuel \(Litres\)/i), '2');
    await user.click(screen.getByRole('button', { name: /Save Daily Usage/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalled();
      expect(screen.getByText(/Daily usage and carbon emissions saved/i)).toBeInTheDocument();
    });
  });

  it('calculates carbon footprint on Carbon Footprint page', async () => {
    const user = userEvent.setup();
    setAuthenticatedSession();
    vi.spyOn(client, 'calculateCarbonFootprint').mockResolvedValueOnce({
      electricity_emissions: 7.16,
      water_emissions: 0.03,
      fuel_emissions: 5.36,
      total_emissions: 12.55,
      unit: 'kg CO2e',
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText(/API Connected/i)).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /^Carbon Footprint$/i }));
    await user.type(screen.getByLabelText(/Electricity \(kWh\)/i), '10');
    await user.type(screen.getByLabelText(/Water \(Litres\)/i), '100');
    await user.type(screen.getByLabelText(/Fuel \(Litres\)/i), '2');
    await user.selectOptions(screen.getByLabelText(/Fuel Type/i), 'diesel');
    await user.click(screen.getByRole('button', { name: /Calculate Carbon Footprint/i }));

    await waitFor(() => {
      expect(screen.getByTestId('total-emissions')).toHaveTextContent('12.550 kg CO2e');
    });
  });

  it('navigates across Predictions, RAG Assistant, Action Plans, Goals, Challenges, Knowledge Hub, Reports & Notifications', async () => {
    const user = userEvent.setup();
    setAuthenticatedSession();

    render(<App />);
    await waitFor(() => expect(screen.getByText(/API Connected/i)).toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: /^AI Predictions$/i }));
    await waitFor(() => {
      expect(screen.getByText(/What-if Sustainability Simulator/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /^AI Sustainability Assistant$/i }));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /Ask a sustainability question/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /^Action Plans$/i }));
    await waitFor(() => {
      expect(screen.getByText(/AI Sustainability Advisor/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /^Goals & Tracking$/i }));
    await waitFor(() => {
      expect(screen.getByText(/My Sustainability Goals/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /^Challenges & Rewards$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Sustainability Achievements/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /^Knowledge Hub$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Sustainability Knowledge Hub/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /^Reports$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Export Your Sustainability Report/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /^Notifications$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Notifications Center/i)).toBeInTheDocument();
    });
  });

  it('asks the AI Sustainability Assistant and shows grounded citations', async () => {
    const user = userEvent.setup();
    setAuthenticatedSession();
    vi.spyOn(client, 'askChatbot').mockResolvedValueOnce({
      question: 'How to save water?',
      answer: 'Install low-flow aerators and fix leaks.',
      grounded: true,
      sources: [
        { document: 'water_conservation.md', section: 'Bathroom', excerpt: 'Low-flow...', score: 0.74 },
      ],
      follow_up_questions: [],
      model: 'openai/gpt-oss-120b',
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText(/API Connected/i)).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /^AI Sustainability Assistant$/i }));
    await user.type(screen.getByLabelText(/Ask a sustainability question/i), 'How to save water?');
    await user.click(screen.getByRole('button', { name: /^Send$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Grounded in Knowledge Base/i)).toBeInTheDocument();
      expect(screen.getByTestId('chat-sources')).toHaveTextContent('water_conservation.md');
    });
  });

  it('supports Organization mode dashboard, profile, threshold, and upload center', async () => {
    const user = userEvent.setup();
    localStorage.setItem(client.TOKEN_STORAGE_KEY, 'mock-org-jwt');
    vi.spyOn(client, 'fetchCurrentUser').mockResolvedValue({
      ...MOCK_USER,
      account_type: 'organization',
    });
    vi.spyOn(client, 'fetchOrganizationEmissions').mockResolvedValue({
      account_type: 'organization',
      organization: {
        id: 'org-1',
        name: 'GreenTech Campus',
        organization_type: 'college_university',
        location: 'Bengaluru',
        occupants_count: 500,
        occupant_label: 'students',
        monthly_threshold_kg_co2e: 5000,
      },
      latest: {
        reporting_period: '2026-10',
        total_emissions_kg: 6200,
        electricity_emissions_kg: 5200,
        water_emissions_kg: null,
        fuel_emissions_kg: 1000,
        electricity_kwh: 7262.5,
        water_litres: null,
        fuel_litres: 432.9,
        fuel_type: 'petrol',
        threshold_status: 'HIGH',
        threshold_variance_pct: 24,
        factor_version: 'v1.0-india-provisional',
        normalized_metrics: { co2_per_occupant: 12.4, co2_per_sqm: null },
      },
      comparison: { available: false, message: 'Not enough historical data for comparison.' },
      series: [{ period: '2026-10', total_emissions_kg: 6200 }],
      history: [],
      total_calculations: 1,
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText('GreenTech Campus')).toBeInTheDocument();
    });
    expect(screen.getByTestId('org-emission-status')).toHaveTextContent('HIGH EMISSION');
    expect(screen.getByRole('button', { name: /^Organization Profile$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Settings$/i })).toBeInTheDocument();

    // Verify simplified Organization sidebar: exact 11 items, no Dataset Import, Notifications, or Threshold Settings in sidebar nav
    const sidebarNav = screen.getByRole('navigation', { name: /Primary navigation/i });
    const navLabels = Array.from(sidebarNav.querySelectorAll('button')).map((b) => b.textContent.trim());
    expect(navLabels).not.toContain('Dataset Import');
    expect(navLabels).not.toContain('Notifications');
    expect(navLabels).not.toContain('Threshold Settings');
    expect(navLabels).not.toContain('Monthly Report Upload');
    expect(navLabels).toContain('Monthly Reports');
    expect(navLabels).toContain('Consumption History');
    expect(navLabels).toContain('Carbon Emissions');
    expect(navLabels).toContain('Analytics');
    expect(navLabels).toContain('AI Predictions');
    expect(navLabels).toContain('AI Recommendations');
    expect(navLabels).toContain('AI Sustainability Assistant');
    expect(navLabels).toContain('Goals & Tracking');
    expect(navLabels).toContain('Organization Profile');
    expect(navLabels).toContain('Settings');

    // Verify Threshold Settings and Reports Center remain accessible via Organization Profile
    await user.click(screen.getByRole('button', { name: /^Organization Profile$/i }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Threshold Settings$/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Reports Center/i })).toBeInTheDocument();
    });

    // Verify Organization Management quick links inside Settings
    await user.click(screen.getByRole('button', { name: /^Settings$/i }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Threshold Settings$/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /^Reports Center$/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /^Notifications History$/i })).toBeInTheDocument();
    });

    // Navigate to Monthly Reports and verify both Upload & Advanced Import tabs work
    await user.click(screen.getByRole('button', { name: /^Monthly Reports$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Consolidated Reports & Supporting Bills/i)).toBeInTheDocument();
    });
    await user.click(screen.getByTestId('tab-advanced-csv-import'));
    await waitFor(() => {
      expect(screen.getByText(/Dataset Import & Quality/i)).toBeInTheDocument();
    });

    // Verify top header notification bell still opens Notifications Center
    await user.click(screen.getByRole('button', { name: /Open notifications/i }));
    await waitFor(() => {
      expect(screen.getByText(/Notifications Center/i)).toBeInTheDocument();
    });
  });

  it('opens Individual Report Analysis page with Data Not Provided for missing categories', async () => {
    const user = userEvent.setup();
    localStorage.setItem(client.TOKEN_STORAGE_KEY, 'mock-org-jwt');
    vi.spyOn(client, 'fetchCurrentUser').mockResolvedValue({
      ...MOCK_USER,
      account_type: 'organization',
    });
    vi.spyOn(client, 'fetchOrganizationReports').mockResolvedValue({
      documents: [
        {
          id: 'doc-csv-1',
          filename: 'october_consolidated.csv',
          document_role: 'primary_report',
          reporting_period: '2026-10',
          reporting_label: 'October 2026',
          validation_status: 'confirmed',
          calculation_summary: { total_emissions_kg: 716 },
        },
      ],
    });
    vi.spyOn(client, 'fetchDocumentDetail').mockResolvedValue({
      document: {
        id: 'doc-csv-1',
        account_type: 'organization',
        document_role: 'primary_report',
        filename: 'october_consolidated.csv',
        reporting_period: '2026-10',
        reporting_label: 'October 2026',
        reporting_frequency: 'monthly',
        start_date: '2026-10-01',
        end_date: '2026-10-31',
        extraction_method: 'csv_parser',
        validation_status: 'confirmed',
      },
      calculation: {
        reporting_period: '2026-10',
        electricity_kwh: 1000,
        water_litres: null,
        fuel_litres: null,
        electricity_emissions_kg: 716,
        water_emissions_kg: null,
        fuel_emissions_kg: null,
        total_emissions_kg: 716,
        contribution_pct: { electricity: 100 },
        factor_version: 'v1.0-india-provisional',
        factors_used: { electricity: 0.716 },
        threshold_kg_co2e: 1000,
        threshold_status: 'LOW',
      },
      recommendations: null,
    });

    render(<App />);
    await waitFor(() => expect(screen.getByRole('button', { name: /^Monthly Reports$/i })).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /^Monthly Reports$/i }));
    await waitFor(() => expect(screen.getByRole('button', { name: /View Analysis/i })).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /View Analysis/i }));

    await waitFor(() => {
      expect(screen.getByTestId('individual-report-page')).toBeInTheDocument();
      expect(screen.getByTestId('report-filename')).toHaveTextContent('october_consolidated.csv');
      expect(screen.getByTestId('individual-total-co2e')).toHaveTextContent('716 kg');
      expect(screen.getByTestId('individual-water')).toHaveTextContent('Data Not Provided');
      expect(screen.getByTestId('individual-status')).toHaveTextContent('Below Threshold');
    });
  });

  it('displays individual dataset carbon analysis from Dataset Import history', async () => {
    const user = userEvent.setup();
    setAuthenticatedSession();
    vi.spyOn(client, 'fetchDatasets').mockResolvedValue({
      imports: [
        {
          id: 'ds-60',
          dataset_name: 'ecopulse_consumption_cleaned',
          original_filename: 'ecopulse_consumption_cleaned.csv',
          total_records: 60,
          valid_records: 60,
          completeness_pct: 100,
          status: 'completed',
          reporting_label: '2026-01-01 to 2026-03-01',
          total_emissions_kg: 534.609,
          classification_status: 'INSUFFICIENT BENCHMARK DATA',
        },
      ],
      quality: { total_records: 60, unique_days: 60, completeness_pct: 100, duplicate_dates: 0, zero_reading_records: 0, outlier_alerts: 0 },
    });
    vi.spyOn(client, 'fetchDatasetAnalysis').mockResolvedValue({
      dataset: { id: 'ds-60', status: 'completed' },
      analysis: {
        dataset_id: 'ds-60',
        account_type: 'household',
        original_filename: 'ecopulse_consumption_cleaned.csv',
        record_count: 60,
        reporting_label: '2026-01-01 to 2026-03-01',
        start_date: '2026-01-01',
        end_date: '2026-03-01',
        factor_version: 'v1.0-india-provisional',
        electricity_kwh: 513.91,
        electricity_emissions_kg: 367.96,
        water_litres: 7842.55,
        water_emissions_kg: 2.353,
        fuel_litres: 71.13,
        fuel_emissions_kg: 164.31,
        total_emissions_kg: 534.609,
        average_daily_emissions_kg: 8.91,
        classification_status: 'INSUFFICIENT BENCHMARK DATA',
        contribution_pct: { electricity: 68.8, water: 0.4, fuel: 30.7 },
        daily_trend: [{ date: '2026-01-01', total_emissions_kg: 9.2 }],
        top_5_highest_days: [{ date: '2026-03-01', total_emissions_kg: 10.443 }],
      },
      recommendations: null,
    });

    render(<App />);
    await waitFor(() => expect(screen.getByRole('button', { name: /^Dataset Import$/i })).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /^Dataset Import$/i }));
    await user.click(screen.getByRole('button', { name: /^History$/i }));
    await waitFor(() => expect(screen.getByRole('button', { name: /View Analysis/i })).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /View Analysis/i }));

    await waitFor(() => {
      expect(screen.getByTestId('dataset-analysis-panel')).toBeInTheDocument();
      expect(screen.getByTestId('dataset-analysis-filename')).toHaveTextContent('ecopulse_consumption_cleaned.csv');
      expect(screen.getByTestId('dataset-total-co2e')).toHaveTextContent('534.609');
      expect(screen.getByTestId('dataset-classification-status')).toHaveTextContent('INSUFFICIENT BENCHMARK DATA');
    });
  });
});
