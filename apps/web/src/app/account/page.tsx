import { Header } from "@/components/brand";
import { AccountPanel } from "@/components/account-panel";

export const metadata = {
  title: "Account | CloudPilot",
  robots: { index: false, follow: false },
};
export default async function AccountPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const failed = (await searchParams).error === "signin";
  return (
    <>
      <Header />
      <main className="min-h-[calc(100vh-72px)] bg-muted/50 px-5 py-12 sm:py-16">
        <div className="mx-auto max-w-2xl space-y-6">
          <div>
            <p className="eyebrow">CloudPilot account</p>
            <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">
              Sign-in and security
            </h1>
          </div>
          {failed && (
            <p
              role="alert"
              className="rounded-xl border border-bad/30 bg-bad/5 p-4 text-sm text-bad"
            >
              Google sign-in could not be completed. Start again with the
              intended account.
            </p>
          )}
          <AccountPanel />
        </div>
      </main>
    </>
  );
}
