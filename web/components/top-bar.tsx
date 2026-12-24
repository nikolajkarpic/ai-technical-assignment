import type { Ref } from "react";
import { ChevronDown, PanelLeft, SlidersHorizontal, SquarePen } from "lucide-react";
import { brandsOf } from "@/components/picker";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { Executive } from "@/lib/client";

type Props = {
  executives: Executive[];
  executive: Executive;
  onSwitch: (executive: Executive) => void;
  onNewChat: () => void;
  sidebarOpen: boolean; // on small screens only, where the sidebar is behind this button
  onToggleSidebar: () => void;
  toggleRef: Ref<HTMLButtonElement>;
  toneOpen: boolean;
  onToggleTone: () => void;
  toneRef: Ref<HTMLButtonElement>;
};

export function TopBar({ executives, executive, onSwitch, onNewChat, sidebarOpen, onToggleSidebar, toggleRef, ...tone }: Props) {
  return (
    <header className="flex items-center gap-2 border-b px-3 py-2 md:px-4">
      <Button
        ref={toggleRef}
        variant="ghost"
        size="icon"
        className="md:hidden"
        aria-label="Chats and reports"
        aria-expanded={sidebarOpen}
        aria-controls="sidebar"
        onClick={onToggleSidebar}
      >
        <PanelLeft aria-hidden />
      </Button>
      <h1 className="mr-auto min-w-0 truncate text-sm font-semibold sm:text-base md:text-lg">Retail data assistant</h1>
      <Button variant="outline" className="max-sm:size-8 max-sm:px-0" onClick={onNewChat}>
        <SquarePen aria-hidden />
        <span className="max-sm:sr-only">New chat</span>
      </Button>
      <Button
        ref={tone.toneRef}
        variant="outline"
        className="max-sm:size-8 max-sm:px-0 aria-expanded:bg-muted"
        aria-expanded={tone.toneOpen}
        onClick={tone.onToggleTone}
      >
        <SlidersHorizontal aria-hidden />
        <span className="max-sm:sr-only">Tone</span>
      </Button>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" className="max-w-32 sm:max-w-none">
            <span className="sr-only">Executive: </span>
            <span className="truncate">{executive.name}</span>
            <ChevronDown aria-hidden />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-72 max-w-[calc(100vw-1.5rem)]">
          <DropdownMenuLabel>Demo: this is not a login.</DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuRadioGroup
            value={executive.id}
            onValueChange={(id) => {
              const next = executives.find((entry) => entry.id === id);
              if (next && next.id !== executive.id) onSwitch(next);
            }}
          >
            {executives.map((entry) => (
              <DropdownMenuRadioItem key={entry.id} value={entry.id} className="flex-col items-start gap-0 py-1.5 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset">
                <span className="font-medium">{entry.name}</span>
                <span className="text-xs">{brandsOf(entry)}</span>
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}
