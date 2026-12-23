import { Button } from "@/components/ui/button";
import type { Executive } from "@/lib/client";

export const brandsOf = (executive: Executive) =>
  executive.all_brands ? "All brands" : executive.brands.join(", ");

type Props = {
  executives: Executive[] | null; // null while loading
  error: string | null;
  onPick: (executive: Executive) => void;
  onRetry: () => void;
};

export function Picker({ executives, error, onPick, onRetry }: Props) {
  return (
    <main className="mx-auto max-w-xl space-y-6 px-4 py-12">
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold">Retail data assistant</h1>
        <p className="text-muted-foreground">Choose who you are. Demo: this is not a login.</p>
      </div>
      {error ? (
        <div role="alert" className="space-y-3">
          <p>{error}</p>
          <Button variant="outline" onClick={onRetry}>
            Try again
          </Button>
        </div>
      ) : !executives ? (
        <p role="status">Loading...</p>
      ) : executives.length === 0 ? (
        <p>No executive has access. Check executives.toml.</p>
      ) : (
        <ul className="space-y-3">
          {executives.map((executive) => (
            <li key={executive.id}>
              <Button
                variant="outline"
                className="h-auto w-full flex-col items-start gap-1 px-4 py-3 text-left whitespace-normal"
                onClick={() => onPick(executive)}
              >
                <span className="text-base font-semibold">{executive.name}</span>
                <span className="font-normal text-muted-foreground">{brandsOf(executive)}</span>
              </Button>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
