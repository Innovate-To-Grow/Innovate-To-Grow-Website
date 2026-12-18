import { memo, type ReactNode } from 'react';
import type { CMSBlock, CMSKnownBlock, CMSKnownBlockType } from '@/features/cms/api';
import { ContactInfoBlock } from '../blocks/content/text/ContactInfoBlock';
import { CtaGroupBlock } from '../blocks/content/lists/CtaGroupBlock';
import { EmbedBlock } from '../blocks/content/embed/EmbedBlock';
import { EmbedWidgetBlock } from '../blocks/content/embed/EmbedWidgetBlock';
import { FaqListBlock } from '../blocks/content/lists/FaqListBlock';
import { HeroBlock } from '../blocks/content/text/HeroBlock';
import { ImageTextBlock } from '../blocks/content/text/ImageTextBlock';
import { LinkListBlock } from '../blocks/content/lists/LinkListBlock';
import { NoticeBlock } from '../blocks/content/text/NoticeBlock';
import { NumberedListBlock } from '../blocks/content/lists/NumberedListBlock';
import { RichTextBlock } from '../blocks/content/text/RichTextBlock';
import { TableBlock } from '../blocks/content/lists/TableBlock';
import { NavigationGridBlock } from '../blocks/navigation/NavigationGridBlock';
import { SectionGroupBlock } from '../blocks/navigation/SectionGroupBlock';
import { ProposalCardsBlock } from '../blocks/showcase/ProposalCardsBlock';
import { SponsorWallBlock } from '../blocks/showcase/SponsorWallBlock';
import { SponsorCustomWallBlock } from '../blocks/showcase/SponsorCustomWallBlock';
import { DynamicFormBlock } from '../blocks/forms/DynamicFormBlock';

type BlockComponentMap = {
  [Type in CMSKnownBlockType]: (props: {
    data: Extract<CMSKnownBlock, {block_type: Type}>['data'];
    previewMode?: boolean;
    priority?: boolean;
    placement?: BlockPlacement;
  }) => ReactNode;
};

/** The page and position of a block, for blocks that record where they were used (dynamic forms). */
interface BlockPlacement {
  route: string;
  sortOrder: number;
}

// Every block type the admin offers (BLOCK_TYPE_CHOICES in
// src/apps/cms/models/content/cms/block_types/choices.py) needs an entry here,
// otherwise blocks of that type render nothing on the site and in the admin
// block preview (BlockPreviewPage renders through this same map).
const BLOCK_COMPONENTS = {
  hero: HeroBlock,
  rich_text: RichTextBlock,
  contact_info: ContactInfoBlock,
  navigation_grid: NavigationGridBlock,
  link_list: LinkListBlock,
  cta_group: CtaGroupBlock,
  faq_list: FaqListBlock,
  image_text: ImageTextBlock,
  notice: NoticeBlock,
  section_group: SectionGroupBlock,
  proposal_cards: ProposalCardsBlock,
  table: TableBlock,
  numbered_list: NumberedListBlock,
  sponsor_wall: SponsorWallBlock,
  sponsor_custom_wall: SponsorCustomWallBlock,
  embed: EmbedBlock,
  embed_widget: EmbedWidgetBlock,
  dynamic_form: DynamicFormBlock,
} satisfies BlockComponentMap;

function isKnownBlock(block: CMSBlock): block is CMSKnownBlock {
  return block.block_type in BLOCK_COMPONENTS;
}

/** Block types whose image can be the page's largest contentful paint. */
const IMAGE_LEAD_BLOCK_TYPES = new Set<string>(['image_text', 'hero']);

function isPresentBlock(block: CMSBlock | null | undefined): block is CMSBlock {
  return Boolean(block);
}

/** Block types that take the LCP `priority` hint, and those rendered differently in the admin preview. */
const PRIORITY_BLOCK_TYPES = new Set<CMSKnownBlockType>(['hero', 'image_text']);
const PREVIEW_AWARE_BLOCK_TYPES = new Set<CMSKnownBlockType>(['embed', 'embed_widget', 'dynamic_form']);
/** Block types told which page they are on (a dynamic form reports it with each submission). */
const PLACEMENT_AWARE_BLOCK_TYPES = new Set<CMSKnownBlockType>(['dynamic_form']);

type AnyBlockComponent = (props: {
  data: CMSKnownBlock['data'];
  previewMode?: boolean;
  priority?: boolean;
  placement?: BlockPlacement;
}) => ReactNode;

function renderKnownBlock(block: CMSKnownBlock, previewMode: boolean, priority: boolean, pageRoute?: string) {
  const type = block.block_type;
  // Sound by construction: the component is looked up by the same block's type, so its data matches.
  const Component = BLOCK_COMPONENTS[type] as AnyBlockComponent;
  return (
    <Component
      key={`${type}-${block.sort_order}`}
      data={block.data}
      {...(PRIORITY_BLOCK_TYPES.has(type) ? {priority} : {})}
      {...(PREVIEW_AWARE_BLOCK_TYPES.has(type) ? {previewMode} : {})}
      {...(PLACEMENT_AWARE_BLOCK_TYPES.has(type) && pageRoute
        ? {placement: {route: pageRoute, sortOrder: block.sort_order}}
        : {})}
    />
  );
}

export const BlockRenderer = memo(
  ({blocks, previewMode = false, prioritizeFirstImage = false, pageRoute}: {
    blocks: Array<CMSBlock | null | undefined>;
    previewMode?: boolean;
    prioritizeFirstImage?: boolean;
    /** The CMS page's own route: placement-aware blocks report it (absent in block previews and embeds). */
    pageRoute?: string;
  }) => (
    <>
      {blocks.filter(isPresentBlock).map((block, index) => {
        if (!isKnownBlock(block)) {
          console.warn(`Unknown CMS block type: ${block.block_type}`);
          return null;
        }
        return renderKnownBlock(
          block,
          previewMode,
          prioritizeFirstImage && index === 0 && IMAGE_LEAD_BLOCK_TYPES.has(block.block_type),
          pageRoute,
        );
      })}
    </>
  ),
);
