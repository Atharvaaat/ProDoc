import type { JsonSchema } from "@/lib/api";
import { cn } from "@/lib/utils";

function typeOf(s: JsonSchema): string {
  if (s.enum) return s.enum.map((v) => JSON.stringify(v)).join(" | ");
  if (s.type === "array" && s.items) return `${typeOf(s.items)}[]`;
  return (s.type as string) ?? "any";
}

/** Compact rendering of an engine's JSON-schema config properties. */
export function SchemaHint({ schema, className }: { schema: JsonSchema | undefined; className?: string }) {
  const props = schema?.properties ? Object.entries(schema.properties) : [];
  if (!props.length) return <p className={cn("text-small text-faint", className)}>No configurable options.</p>;
  return (
    <div className={cn("overflow-hidden rounded-md border border-line", className)}>
      <table className="w-full text-small">
        <tbody>
          {props.map(([name, p]) => (
            <tr key={name} className="border-b border-line last:border-0">
              <td className="w-0 px-2.5 py-1.5 align-top font-mono text-code whitespace-nowrap text-ink">{name}</td>
              <td className="px-2.5 py-1.5 align-top font-mono text-code break-all text-muted">{typeOf(p)}</td>
              <td className="px-2.5 py-1.5 align-top text-muted">
                {p.description}
                {p.default !== undefined && (
                  <span className="ml-1 text-faint">
                    default <code className="text-code">{JSON.stringify(p.default)}</code>
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
