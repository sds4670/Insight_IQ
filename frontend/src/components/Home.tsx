export default function Home() {
  return (
    <section>
      <h1 className="text-xl font-semibold text-accent">Welcome to InsightIQ</h1>
      <p className="mt-2 max-w-prose text-gray-600">
        Ask questions about your business data in plain English. To get started,
        add a dataset from the left panel, then type a question below.
      </p>
      <ol className="mt-4 list-decimal space-y-1 pl-5 text-gray-600">
        <li>Add a data file</li>
        <li>Ask a question</li>
        <li>Read the answer</li>
      </ol>
    </section>
  );
}
