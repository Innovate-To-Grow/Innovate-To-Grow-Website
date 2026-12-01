export interface User {
  member_uuid: string;
  /** Primary email, or "" for a phone-only account. Always present from the backend. */
  email: string;
  /** Primary phone in E.164, or "" for an email-only account. Optional for backward
   * compatibility with sessions stored before phone auth shipped. */
  phone?: string;
  profile_image?: string;
  is_staff?: boolean;
  /** Optional: sessions stored before names were carried have none until the next session check. */
  first_name?: string;
  last_name?: string;
}

export interface AuthTokens {
  access: string;
  refresh: string;
}

export type AuthNextStep = 'account' | 'complete_profile';
export type EmailAuthSource = 'login' | 'subscribe' | 'event_registration' | 'register';
export type EmailAuthFlow = 'auth' | 'login' | 'register';
export type PhoneAuthSource = 'login' | 'subscribe' | 'event_registration';

export interface LoginResponse {
  message: string;
  access: string;
  refresh: string;
  user: User;
  next_step?: AuthNextStep;
  requires_profile_completion?: boolean;
  redirect_to?: string;
}

export interface EmailAuthRequestResponse {
  message: string;
}

export interface PhoneAuthRequestResponse extends EmailAuthRequestResponse {
  challenge_id?: string;
}

export interface SmsChallengeResponse extends MessageResponse {
  challenge_id?: string;
}

export interface EmailAuthVerifyResponse extends LoginResponse {
  next_step: AuthNextStep;
  requires_profile_completion: boolean;
}

export interface RegisterResponse {
  message: string;
  next_step: string;
  /** Returned only to the browser that chose the password; send it back with the code to apply that password. */
  registration_token?: string;
}

export interface MessageResponse {
  message: string;
}

export interface VerificationTokenResponse {
  message: string;
  verification_token: string;
}

export interface PasswordChangeRequestResponse {
  message: string;
  /** Channel the verification code was sent through (email, or SMS for phone-only accounts). */
  channel?: 'email' | 'sms';
  /** Masked destination for display, e.g. "(•••) •••-4567". */
  destination?: string;
  /** Durable identifier for an SMS challenge; absent for email or legacy flows. */
  challenge_id?: string;
}

export interface AccountEmailsResponse {
  emails: string[];
}

export interface ProfileResponse {
  member_uuid: string;
  email: string;
  email_verified: boolean;
  primary_email_id: string | null;
  first_name: string;
  middle_name: string;
  last_name: string;
  organization: string;
  title: string;
  email_subscribe: boolean;
  is_staff: boolean;
  is_active: boolean;
  date_joined: string;
  profile_image?: string;
}

export interface ContactEmail {
  id: string;
  email_address: string;
  email_type: 'primary' | 'secondary' | 'other';
  subscribe: boolean;
  verified: boolean;
  created_at: string;
}

export interface ContactPhone {
  id: string;
  phone_number: string;
  region: string;
  region_display: string;
  subscribe: boolean;
  verified: boolean;
  created_at: string;
}
