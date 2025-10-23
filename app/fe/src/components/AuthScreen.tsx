import { FormEvent, useState } from "react";

import { APIError, api, type User } from "@/lib/api";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui/tabs";
import { ThemeToggle } from "@/components/ThemeToggle";

interface AuthScreenProps {
  onAuthenticated: (user: User) => void;
}

type FormState = {
  email: string;
  password: string;
  fullName: string;
};

const parseApiErrorMessage = (message: string): string => {
  try {
    const parsed = JSON.parse(message);
    if (parsed && typeof parsed === "object") {
      if (Array.isArray(parsed.detail)) {
        return parsed.detail.join(", ");
      }
      if (parsed.detail) {
        return String(parsed.detail);
      }
    }
  } catch {
    // Ignore JSON parsing errors and fall back to original message
  }
  return message;
};

export function AuthScreen({ onAuthenticated }: AuthScreenProps) {
  const [activeTab, setActiveTab] = useState<"login" | "signup">("login");
  const [formState, setFormState] = useState<FormState>({
    email: "",
    password: "",
    fullName: "",
  });
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleInputChange = (field: keyof FormState) => (value: string) => {
    setFormState((prev) => ({
      ...prev,
      [field]: value,
    }));
  };

  const resetPasswordFields = () =>
    setFormState((prev) => ({
      ...prev,
      password: "",
    }));

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setIsSubmitting(true);
    setError(null);

    try {
      if (activeTab === "login") {
        const user = await api.auth.login(
          formState.email,
          formState.password
        );
        onAuthenticated(user);
      } else {
        const user = await api.auth.signup(
          formState.email,
          formState.password,
          formState.fullName
        );
        onAuthenticated(user);
      }
      resetPasswordFields();
    } catch (err) {
      console.error("Authentication failed:", err);

      if (err instanceof APIError) {
        setError(
          err.status === 401
            ? "Incorrect email or password. Please try again."
            : parseApiErrorMessage(err.message) || "Authentication failed."
        );
      } else {
        setError("Unable to reach the server. Please try again later.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const renderLoginForm = () => (
    <form className="space-y-4" onSubmit={handleSubmit}>
      <div className="space-y-2">
        <label className="text-sm font-medium">Email</label>
        <Input
          type="email"
          autoComplete="email"
          placeholder="you@example.com"
          value={formState.email}
          onChange={(event) => handleInputChange("email")(event.target.value)}
          required
        />
      </div>

      <div className="space-y-2">
        <label className="text-sm font-medium">Password</label>
        <Input
          type="password"
          autoComplete="current-password"
          placeholder="••••••••"
          value={formState.password}
          onChange={(event) =>
            handleInputChange("password")(event.target.value)
          }
          minLength={8}
          required
        />
      </div>

      {error && (
        <p className="text-destructive text-sm">{error}</p>
      )}

      <Button type="submit" className="w-full" disabled={isSubmitting}>
        {isSubmitting ? "Signing in..." : "Sign in"}
      </Button>
    </form>
  );

  const renderSignupForm = () => (
    <form className="space-y-4" onSubmit={handleSubmit}>
      <div className="space-y-2">
        <label className="text-sm font-medium">Email</label>
        <Input
          type="email"
          autoComplete="email"
          placeholder="you@example.com"
          value={formState.email}
          onChange={(event) => handleInputChange("email")(event.target.value)}
          required
        />
      </div>

      <div className="space-y-2">
        <label className="text-sm font-medium">Display name</label>
        <Input
          type="text"
          autoComplete="name"
          placeholder="Your name"
          value={formState.fullName}
          onChange={(event) =>
            handleInputChange("fullName")(event.target.value)
          }
          required
        />
      </div>

      <div className="space-y-2">
        <label className="text-sm font-medium">Password</label>
        <Input
          type="password"
          autoComplete="new-password"
          placeholder="At least 8 characters"
          value={formState.password}
          onChange={(event) =>
            handleInputChange("password")(event.target.value)
          }
          minLength={8}
          required
        />
      </div>

      {error && (
        <p className="text-destructive text-sm">{error}</p>
      )}

      <Button type="submit" className="w-full" disabled={isSubmitting}>
        {isSubmitting ? "Creating account..." : "Sign up"}
      </Button>
    </form>
  );

  return (
    <div className="relative flex h-screen items-center justify-center bg-background px-4">
      <div className="absolute right-4 top-4">
        <ThemeToggle />
      </div>
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>Welcome to II-Chat</CardTitle>
          <CardDescription>
            Sign in or create an account to start chatting with the agent.
          </CardDescription>
        </CardHeader>

        <CardContent>
          <Tabs
            value={activeTab}
            onValueChange={(value) => {
              setActiveTab(value as "login" | "signup");
              setError(null);
            }}
          >
            <TabsList className="mb-4 grid w-full grid-cols-2">
              <TabsTrigger value="login">Sign in</TabsTrigger>
              <TabsTrigger value="signup">Sign up</TabsTrigger>
            </TabsList>
            <TabsContent value="login">{renderLoginForm()}</TabsContent>
            <TabsContent value="signup">{renderSignupForm()}</TabsContent>
          </Tabs>
        </CardContent>
      </Card>
    </div>
  );
}
