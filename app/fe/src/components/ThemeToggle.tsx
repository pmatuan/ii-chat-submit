import { Moon, Sun } from 'lucide-react';

import { Button } from '@/components/ui/button';
import React from 'react';
import { useTheme } from '@/lib/theme';

export const ThemeToggle: React.FC = () => {
    const { theme, setTheme } = useTheme();

    const toggleTheme = () => {
        if (theme === 'dark') {
            setTheme('light');
            return;
        }

        setTheme('dark');
    };

    const getIcon = () => {
        if (theme === 'dark') {
            return <Moon size={16} />;
        }

        return <Sun size={16} />;
    };

    const getTooltip = () => {
        if (theme === 'dark') {
            return 'Switch to light mode';
        }

        return 'Switch to dark mode';
    };

    return (
        <Button
            variant="ghost"
            size="sm"
            onClick={toggleTheme}
            className="text-muted-foreground hover:text-foreground hover:bg-accent"
            title={getTooltip()}
        >
            {getIcon()}
        </Button>
    );
};
