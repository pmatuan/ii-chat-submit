import { LogOut, SquarePen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/ThemeToggle";

interface HeaderProps {
  hasHistory: boolean;
  onNewChat?: () => void;
  onLogout?: () => void;
  userEmail?: string;
}

export const Header: React.FC<HeaderProps> = ({
  hasHistory,
  onNewChat,
  onLogout,
  userEmail,
}) => {
  return (
    <>
      {/* Top left - New chat button (only show when there's history) */}
      {hasHistory && (
        <div className="fixed top-4 left-4 z-10">
          <Button
            variant="ghost"
            className="text-muted-foreground hover:text-foreground hover:bg-accent"
            onClick={onNewChat ?? (() => window.location.reload())}
            title="New chat"
          >
            <SquarePen size={16} />
          </Button>
        </div>
      )}

      {/* Top right - User info, logout, and theme toggle */}
      <div className="fixed top-4 right-4 z-10 flex items-center gap-2">
        {userEmail && (
          <span className="hidden text-sm text-muted-foreground sm:inline">
            {userEmail}
          </span>
        )}
        {onLogout && (
          <Button
            variant="ghost"
            size="sm"
            className="text-muted-foreground hover:text-foreground hover:bg-accent"
            onClick={onLogout}
            title="Log out"
          >
            <LogOut size={14} className="mr-1" />
            <span className="hidden sm:inline">Log out</span>
          </Button>
        )}
        <ThemeToggle />
      </div>
    </>
  );
};
