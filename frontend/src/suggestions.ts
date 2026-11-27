/** Questions the sample Filings can answer, offered only while that Filing is ready. */
const SAMPLES: Record<string, string> = {
  "ETR-2017-page_26.pdf":
    "What was the percentage change in Entergy Wholesale Commodities' net revenue from 2015 to 2016?",
  "ETR-2008-page_355.pdf":
    "How much of the change in Entergy New Orleans' net revenue from 2007 to 2008 came from rider revenue?",
  "ETR-2015-page_109.pdf":
    "In Entergy's 2014 FERC compliance filing, how did payments differ between Entergy Arkansas and Entergy New Orleans?",
};

export const suggestionsFor = (readyFilings: string[]) =>
  Object.entries(SAMPLES).flatMap(([name, question]) =>
    readyFilings.includes(name) ? [question] : [],
  );
