"use client";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/states";

export default function PageError({ retry }: { error: unknown; retry: () => void }) {
  return (
    <Notice
      tone="error"
      live
      title="Diese Ansicht konnte nicht dargestellt werden."
      actions={
        <Button size="sm" onClick={retry}>
          Ansicht neu laden
        </Button>
      }
    >
      Ihre Daten sind davon nicht betroffen. Hilft das Neuladen nicht, melden Sie sich bitte bei der Administration.
    </Notice>
  );
}
