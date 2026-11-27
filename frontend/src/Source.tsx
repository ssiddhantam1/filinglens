import { type Evidence, filingPageUrl } from "./api";

/** Where a piece of Evidence can be checked. */
export function Source({ evidence }: { evidence: Evidence }) {
  if (evidence.kind === "web") {
    return (
      <p>
        <External url={evidence.location.url}>{evidence.location.title}</External> (web page, not
        verified)
      </p>
    );
  }
  if (evidence.kind === "query_row") {
    const { dataset, url, query } = evidence.location;
    return (
      <>
        <p>
          {dataset}
          {url && (
            <>
              : <External url={url}>the filing on sec.gov</External>
            </>
          )}
        </p>
        <details className="mt-2">
          <summary className="cursor-pointer font-medium">Query used</summary>
          <pre className="mt-1 overflow-x-auto rounded-lg bg-slate-900 p-3 text-xs whitespace-pre-wrap text-slate-200">
            {query}
          </pre>
        </details>
      </>
    );
  }
  const { filing_id, filing_name, page } = evidence.location;
  return (
    <External url={filingPageUrl(filing_id, page)}>
      {filing_name}, page {page}
    </External>
  );
}

function External({ url, children }: { url: string; children: React.ReactNode }) {
  // Addresses come from outside, so only ordinary web and local paths become links.
  if (!/^(https?:\/\/|\/api\/)/i.test(url)) return <span>{children}</span>;
  return (
    <a href={url} target="_blank" rel="noreferrer" className="text-primary underline">
      {children}
    </a>
  );
}
