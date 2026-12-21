/** Options of {@link slugify}. */
export interface SlugifyOptions {
  /** The text between words. Default "-". */
  separator?: string;
  /** The longest slug, cut at a word boundary. Default: no limit. */
  maxLength?: number;
}

/** A URL slug of `text`: lowercase ASCII words joined by the separator. */
export function slugify(text: string, options: SlugifyOptions = {}): string {
  const separator = options.separator ?? "-";
  const words =
    text
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .match(/[a-z0-9]+/g) ?? [];
  let slug = "";
  for (const word of words) {
    const next = slug ? slug + separator + word : word;
    if (options.maxLength !== undefined && next.length > options.maxLength) break;
    slug = next;
  }
  return slug;
}
