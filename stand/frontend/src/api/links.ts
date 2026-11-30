import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, isNotFound, unwrap, type Link } from "./client";
import { useOwnedLinks } from "../lib/owned";

export const maxOwnedLookup = 100;

export const linkKeys = {
  all: ["links"] as const,
  owned: (slugs: string[]) => ["links", "owned", slugs] as const,
  detail: (slug: string) => ["links", "detail", slug] as const,
};

export type LinkDraft = {
  target_url: string;
  expires_at?: string;
};

export function useOwnedLinkList(slugs: string[]) {
  const lookup = slugs.slice(0, maxOwnedLookup);
  return useQuery({
    queryKey: linkKeys.owned(lookup),
    queryFn: () =>
      unwrap(api.GET("/api/links", { params: { query: { slug: lookup, limit: maxOwnedLookup } } })),
    enabled: lookup.length > 0,
    select: (page) => page.items,
  });
}

export function useLink(slug: string) {
  return useQuery({
    queryKey: linkKeys.detail(slug),
    queryFn: () => unwrap(api.GET("/api/links/{slug}", { params: { path: { slug } } })),
    retry: (failures, error) => !isNotFound(error) && failures < 2,
  });
}

export function useCreateLink() {
  const queryClient = useQueryClient();
  const { remember } = useOwnedLinks();
  return useMutation({
    mutationFn: (draft: LinkDraft & { slug?: string }) => unwrap(api.POST("/api/links", { body: draft })),
    onSuccess: (created) => {
      remember(created.link.slug, created.manage_token);
      queryClient.setQueryData(linkKeys.detail(created.link.slug), created.link);
      return queryClient.invalidateQueries({ queryKey: linkKeys.all });
    },
  });
}

export function useUpdateLink(slug: string, token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (draft: LinkDraft) =>
      unwrap(
        api.PUT("/api/links/{slug}", {
          params: { path: { slug } },
          headers: authorization(token),
          body: draft,
        }),
      ),
    onSuccess: (link: Link) => {
      queryClient.setQueryData(linkKeys.detail(slug), link);
      return queryClient.invalidateQueries({ queryKey: linkKeys.all });
    },
  });
}

export function useDeleteLink(slug: string, token: string, onDeleted: () => void) {
  const queryClient = useQueryClient();
  const { forget } = useOwnedLinks();
  return useMutation({
    mutationFn: () =>
      unwrap(api.DELETE("/api/links/{slug}", { params: { path: { slug } }, headers: authorization(token) })),
    onSuccess: () => {
      onDeleted();
      forget([slug]);
      queryClient.removeQueries({ queryKey: linkKeys.detail(slug) });
      return queryClient.invalidateQueries({ queryKey: linkKeys.all });
    },
  });
}

function authorization(token: string) {
  return { Authorization: `Bearer ${token}` };
}
