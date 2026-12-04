import NextAuth from "next-auth";
import GoogleProvider from "next-auth/providers/google";
import GithubProvider from "next-auth/providers/github";
import CredentialsProvider from "next-auth/providers/credentials";

import { apiUrl } from "@/lib/api";

const demoEmail = process.env.DEMO_EMAIL;
const demoPassword = process.env.DEMO_PASSWORD;

export const authOptions = {
  providers: [
    CredentialsProvider({
      name: "Credentials",
      credentials: {
        email: { label: "Email", type: "email" },
        password: { label: "Password", type: "password" },
      },
      async authorize(credentials) {
        // Password sign-in is opt-in: configure DEMO_EMAIL and DEMO_PASSWORD
        // to enable it. Leave them blank to require an OAuth provider.
        if (!demoEmail || !demoPassword) return null;

        if (
          credentials?.email === demoEmail &&
          credentials?.password === demoPassword
        ) {
          return {
            id: "demo-user",
            email: credentials.email,
            name: process.env.DEMO_NAME || "Automa Demo",
            accessToken: "mock-jwt-token",
            refreshToken: "mock-refresh-token",
          };
        }

        return null;
      },
    }),
    GoogleProvider({
      clientId: process.env.GOOGLE_CLIENT_ID || "mock-google-client-id",
      clientSecret:
        process.env.GOOGLE_CLIENT_SECRET || "mock-google-client-secret",
    }),
    GithubProvider({
      clientId: process.env.GITHUB_CLIENT_ID || "mock-github-client-id",
      clientSecret:
        process.env.GITHUB_CLIENT_SECRET || "mock-github-client-secret",
    }),
  ],
  pages: {
    signIn: "/login",
  },
  callbacks: {
    async jwt({ token, user, account }) {
      if (account && user) {
        if (account.provider === "google" || account.provider === "github") {
          try {
            const providerToken = account.id_token || account.access_token;
            const res = await fetch(apiUrl("/api/auth/social-login/"), {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                provider: account.provider,
                token: providerToken,
              }),
            });
            const data = await res.json();
            if (res.ok) {
              token.accessToken = data.tokens.access;
              token.user = data.user;
            }
          } catch (error) {
            console.error("Django OAuth verification failed", error);
          }
        }
      }
      return token;
    },
    async session({ session, token }) {
      if (token?.accessToken) {
        session.accessToken = token.accessToken;
        session.user = token.user;
      }
      return session;
    },
    async redirect({ url, baseUrl }) {
      if (url.startsWith("/")) return `${baseUrl}${url}`;
      else if (new URL(url).origin === baseUrl) return url;
      return baseUrl;
    },
  },
};

const handler = NextAuth(authOptions);

export { handler as GET, handler as POST };
