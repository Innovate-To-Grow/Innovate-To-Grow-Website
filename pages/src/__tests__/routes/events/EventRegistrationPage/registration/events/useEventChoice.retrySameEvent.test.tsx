import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {MemoryRouter, Route, Routes} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {EventRegistrationPage} from '@/routes/events/EventRegistrationPage/page/EventRegistrationPage';
import {registrationOptions} from '@/__tests__/routes/events/EventRegistrationPage/page/eventRegistrationPageFixtures';

const mockUseAuth = vi.fn();
const mockNavigate = vi.fn();
const mockFetchRegistrationEvents = vi.fn();
const mockFetchRegistrationOptions = vi.fn();

vi.mock('@/features/auth', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/auth')>();
  return {...actual, useAuth: () => mockUseAuth(), updateProfileFields: vi.fn()};
});

vi.mock('@/features/events/api', async () => {
  const actual = await vi.importActual<typeof import('@/features/events/api')>('@/features/events/api');
  return {
    ...actual,
    fetchRegistrationEvents: (...args: unknown[]) => mockFetchRegistrationEvents(...args),
    fetchRegistrationOptions: (...args: unknown[]) => mockFetchRegistrationOptions(...args),
    createRegistration: vi.fn(),
    sendPhoneCode: vi.fn(),
    verifyPhoneCode: vi.fn(),
  };
});

vi.mock('react-router', async () => {
  const actual = await vi.importActual<typeof import('react-router')>('react-router');
  return {...actual, useNavigate: () => mockNavigate};
});

const events = [
  {id: 'e1', name: 'Demo Day', slug: 'demo-day', date: '2026-05-01', location: 'Campus', description: '', registration: null},
  {id: 'e2', name: 'Expo Day', slug: 'expo-day', date: '2026-06-01', location: 'Campus', description: '', registration: null},
];

describe('retrying the same event after a failed options load', () => {
  afterEach(() => cleanup());

  beforeEach(() => {
    mockUseAuth.mockReset();
    mockNavigate.mockReset();
    mockFetchRegistrationEvents.mockReset();
    mockFetchRegistrationOptions.mockReset();
    mockUseAuth.mockReturnValue({
      isAuthenticated: true,
      requiresProfileCompletion: false,
      requestEmailAuthCode: vi.fn(),
      verifyEmailAuthCode: vi.fn(),
      requestPhoneAuthCode: vi.fn(),
      verifyPhoneAuthCode: vi.fn(),
    });
    mockFetchRegistrationEvents.mockResolvedValue(events);
    // First options request fails transiently (5xx), every later one succeeds.
    mockFetchRegistrationOptions
      .mockRejectedValueOnce({response: {status: 503, data: {detail: 'A server error occurred. Please try again later.'}}})
      .mockResolvedValue(registrationOptions());
  });

  it('clicking Register on the linked event reloads its options', async () => {
    render(
      <MemoryRouter initialEntries={['/event-registration?event=demo-day']}>
        <Routes>
          <Route path="/event-registration" element={<EventRegistrationPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await screen.findByRole('alert');
    await screen.findByRole('heading', {name: 'Demo Day'});
    expect(mockFetchRegistrationOptions).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getAllByRole('button', {name: 'Register'})[0]);
    await waitFor(() => expect(mockFetchRegistrationOptions).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('Select a Ticket')).toBeTruthy();
  });
});
