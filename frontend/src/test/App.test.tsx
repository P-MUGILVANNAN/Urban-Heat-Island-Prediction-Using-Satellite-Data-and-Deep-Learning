import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { describe, expect, it } from 'vitest';
import { AuthProvider } from '../hooks/useAuth';
import { LoginPage } from '../pages/auth/LoginPage';
import { RegisterPage } from '../pages/auth/RegisterPage';

function renderWithProviders(ui: React.ReactElement) {
  const qc = new QueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

describe('UHI Frontend Auth & Layout', () => {
  it('renders login page with email and password fields', () => {
    renderWithProviders(<LoginPage />);
    expect(screen.getByText(/Urban Heat Island Prediction/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/researcher@uhi-research.org/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Sign In/i })).toBeInTheDocument();
  });

  it('renders registration page with submit button', () => {
    renderWithProviders(<RegisterPage />);
    expect(screen.getByText(/Researcher Registration/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Create Account/i })).toBeInTheDocument();
  });
});
