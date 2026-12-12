/**
 * The desktop's part of the web app's sidebar header (frontend's
 * `@/components/sidebar-header-extra` resolves here): the button that opens
 * the stage. 🤘 in front of the camera does the same, both ways.
 */

import { HandMetal } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { setMode } from "@/web/mode";

export function SidebarHeaderExtra() {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="sm"
          className="text-brand group-data-[collapsible=icon]:hidden"
          onClick={() => setMode("stage")}
        >
          <HandMetal />
          Palco
        </Button>
      </TooltipTrigger>
      <TooltipContent side="bottom">Abrir o palco (ou 🤘 para a câmara)</TooltipContent>
    </Tooltip>
  );
}
