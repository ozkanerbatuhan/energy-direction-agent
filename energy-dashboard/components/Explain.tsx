import type { ModelInfo } from "@/lib/api";
import type { Format, Messages } from "@/lib/i18n";

/** Accuracy from the walk-forward test that the training script stores in model.json. */
export function ModelCard({ model, m, f }: { model: ModelInfo; m: Messages; f: Format }) {
  const bands = model.accuracy_by_confidence ?? [];
  const accuracy = f.percent(model.walk_forward_accuracy);
  return (
    <section className="panel p-4 sm:p-5">
      <h2 className="font-semibold">{m.model.title}</h2>
      <p className="mt-2 text-sm text-ink-2">
        {model.baseline_accuracy
          ? m.model.summary(accuracy, f.percent(model.baseline_accuracy))
          : m.model.summaryShort(accuracy)}
      </p>
      {bands.length > 0 && (
        <>
          <p className="mt-3 text-sm text-ink-2">{m.model.bands}</p>
          <dl className="mt-2 grid gap-2.5 text-sm">
            {bands.map((band) => (
              <div key={band.from} className="grid grid-cols-2 items-baseline gap-x-3">
                <dt className="tabular-nums">{m.model.band(f.percent(band.from), f.percent(band.to))}</dt>
                <dd className="text-right font-medium tabular-nums">{m.model.right(f.percent(band.accuracy))}</dd>
                <div className="col-span-2 mt-1 h-1.5 rounded-full bg-sunken" aria-hidden="true">
                  <div className="h-full rounded-full bg-ink-3" style={{ width: `${band.accuracy * 100}%` }} />
                </div>
              </div>
            ))}
          </dl>
        </>
      )}
      <p className="mt-3 text-sm text-ink-2">{m.model.trained(f.longDay(model.trained_at))}</p>
    </section>
  );
}

export function Glossary({ m }: { m: Messages }) {
  return (
    <section className="panel p-4 sm:p-5">
      <h2 className="font-semibold">{m.glossary.title}</h2>
      <dl className="mt-2 grid gap-2 text-sm">
        {m.glossary.items.map(([term, meaning]) => (
          <div key={term}>
            <dt className="font-medium">{term}</dt>
            <dd className="text-ink-2">{meaning}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
