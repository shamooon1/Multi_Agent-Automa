import NextAuth from "next-auth"
import GoogleProvider from "next-auth/providers/google"
import GithubProvider from "next-auth/providers/github"

import CredentialsProvider from "next-auth/providers/credentials"

export const authOptions = {
  providers: [
    CredentialsProvider({
      name: 'Credentials',
      credentials: {
        email: { label: "Email", type: "email" },
        password: { label: "Password", type: "password" }
      },
      async authorize(credentials) {
        if (
          credentials?.email === "shamoonkhosa97@gmail.com" &&
          credentials?.password === "shamoon_123"
        ) {
          return {
            id: "1",
            email: credentials.email,
            name: "Shamoon Khosa",
            accessToken: "mock-jwt-token",
            refreshToken: "mock-refresh-token"
          };
        }
        
        // Returning null tells NextAuth the credentials were bad
        return null;
      }
    }),
    GoogleProvider({
      clientId: process.env.GOOGLE_CLIENT_ID || "mock-google-client-id",
      clientSecret: process.env.GOOGLE_CLIENT_SECRET || "mock-google-client-secret",
    }),
    GithubProvider({
      clientId: process.env.GITHUB_CLIENT_ID || "mock-github-client-id",
      clientSecret: process.env.GITHUB_CLIENT_SECRET || "mock-github-client-secret",
    }),
  ],
  pages: {
    signIn: '/login',
  },
  callbacks: {
    async jwt({ token, user, account }) {
      if (account && user) {
        if (account.provider === 'google' || account.provider === 'github') {
          try {
            const providerToken = account.id_token || account.access_token;
            const res = await fetch('http://127.0.0.1:8000/api/auth/social-login/', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ 
                provider: account.provider, 
                token: providerToken 
              })
            });
            const data = await res.json();
            if (res.ok) {
              token.accessToken = data.tokens.access;
              token.user = data.user;
            }
          } catch (e) {
            console.error("Django OAuth verification failed", e);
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
      if (url.startsWith("/")) return `${baseUrl}${url}`
      else if (new URL(url).origin === baseUrl) return url
      return baseUrl
    }
  }
}

const handler = NextAuth(authOptions)

export { handler as GET, handler as POST }
