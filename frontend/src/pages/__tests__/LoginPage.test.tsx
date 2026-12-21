/**
 * LoginPage.test.tsx — Ticket 01 (OAuth hardening)
 *
 * Verifies the login page privacy fix: the unapproved notice is static and the
 * `email` query parameter is never read or rendered (anti-spoofing).
 */
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import LoginPage from '../LoginPage';

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <LoginPage />
    </MemoryRouter>,
  );
}

describe('LoginPage', () => {
  it('shows the unapproved notice for error=not_approved', () => {
    renderAt('/login?error=not_approved');
    expect(screen.getByText('Kein Zugang.')).toBeInTheDocument();
  });

  it('renders a static unapproved message without any email address', () => {
    renderAt('/login?error=not_approved');
    expect(screen.getByText(/wurde noch nicht freigeschaltet/)).toBeInTheDocument();
  });

  it('ignores an email query parameter and never renders it', () => {
    renderAt('/login?error=not_approved&email=hacker@example.com');
    expect(screen.getByText('Kein Zugang.')).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent('hacker@example.com');
    expect(document.body).not.toHaveTextContent('hacker@');
  });

  it('shows the denied notice for error=denied', () => {
    renderAt('/login?error=denied');
    expect(screen.getByText('Anmeldung abgebrochen.')).toBeInTheDocument();
  });

  it('renders no warning banner without an error parameter', () => {
    renderAt('/login');
    expect(screen.queryByText('Kein Zugang.')).not.toBeInTheDocument();
    expect(screen.queryByText('Anmeldung abgebrochen.')).not.toBeInTheDocument();
  });
});