"use client";

import { useId, useRef, useState } from "react";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { rate, reason, type Rating } from "@/lib/client";

// The API has the same limit.
const MAX_COMMENT = 1000;
const CHOICES = [
  { value: "good", label: "Good answer", icon: ThumbsUp },
  { value: "bad", label: "Bad answer", icon: ThumbsDown },
] as const;

// The field of the last answer opens below the visible part of the chat.
const reveal = (element: HTMLFormElement | null) => {
  element?.scrollIntoView({ block: "nearest" });
};

type Props = { executive: string; answerId: string; initial: Rating | null };

/** The two buttons below an answer, and the comment field after "bad". */
export function RatingButtons({ executive, answerId, initial }: Props) {
  const [shown, setShown] = useState({ rating: initial, asking: false }); // asking: the comment field is open
  const [comment, setComment] = useState("");
  const [storing, setStoring] = useState(false); // one at a time, so that what is shown is what is stored
  const [error, setError] = useState<string | null>(null);
  const [thanks, setThanks] = useState(false);
  const bad = useRef<HTMLButtonElement>(null);
  const field = useId();

  async function store(rating: Rating | null, text?: string) {
    if (storing) return;
    const before = shown;
    setStoring(true);
    setError(null);
    setThanks(false);
    // A click shows at once. A comment keeps its field until it is stored.
    if (text === undefined) setShown({ rating, asking: rating === "bad" });
    try {
      await rate(executive, answerId, rating, text);
      if (text === undefined) return;
      bad.current?.focus(); // the focused field goes away
      setShown({ rating, asking: false });
      setComment("");
      setThanks(true);
    } catch (failure) {
      setShown(before);
      setError(`Your rating was not saved. ${reason(failure)}`);
    } finally {
      setStoring(false);
    }
  }

  return (
    <div className="max-w-[70ch] space-y-2">
      <div role="group" aria-label="Rate this answer" className="flex gap-1">
        {CHOICES.map(({ value, label, icon: Icon }) => {
          const chosen = shown.rating === value;
          return (
            // aria-disabled, not disabled: a disabled button loses the keyboard focus.
            <Button
              key={value}
              ref={value === "bad" ? bad : undefined}
              variant={chosen ? "secondary" : "ghost"}
              size="icon-sm"
              className="aria-disabled:opacity-50"
              aria-label={label}
              title={label}
              aria-pressed={chosen}
              aria-disabled={storing}
              onClick={() => store(chosen ? null : value)}
            >
              <Icon aria-hidden fill={chosen ? "currentColor" : "none"} />
            </Button>
          );
        })}
      </div>
      {shown.asking && (
        <form
          ref={reveal}
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (comment.trim()) store("bad", comment.trim());
          }}
        >
          <label htmlFor={field} className="block text-sm">
            What was wrong? (optional)
          </label>
          <Textarea
            id={field}
            maxLength={MAX_COMMENT}
            readOnly={storing}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
          />
          <Button type="submit" variant="outline" size="sm" disabled={!comment.trim()} aria-disabled={storing}>
            Send
          </Button>
        </form>
      )}
      {error && (
        <p role="alert" className="text-sm font-medium text-destructive">
          {error}
        </p>
      )}
      {/* Always there: a live region added together with its text is often not announced. */}
      <p aria-live="polite" className="text-sm text-muted-foreground empty:sr-only">
        {thanks && "Thank you. Your comment was saved."}
      </p>
    </div>
  );
}
