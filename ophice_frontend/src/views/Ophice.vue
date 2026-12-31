<template>
	<!--
		Ophice (#2053, #2070): its own app at /ophice, full screen. The map is the whole window; the
		menus and everything else float over it as cards (#2447).
	-->
	<div class="relative h-full min-h-0 overflow-hidden bg-surface-gray-1 text-ink-gray-9" :style="rootStyle">
		<!-- Ophice's background, one for everyone (#2053); the button is in the map tools. -->
		<input
			ref="backgroundInput"
			type="file"
			accept="image/png,image/jpeg,image/webp,image/gif"
			class="hidden"
			@change="uploadBackground"
		/>

		<!-- Search: people, spaces, meeting areas, flags and meeting points by name. Not in a
		     meeting's tiles: the chat has the top left there. -->
		<MapSearch v-if="me && !inTiles" ref="mapSearch" :behind="bubbleList.some(isCallBubble)" @pick="onSearchPick" @moved="cardInsets.measure()" />
		<!-- The stage has no z-index on purpose (#2447): its cards stack with the menus by the
		     layer scale, not inside the map's layer. -->
		<div
			id="ophice-stage"
			ref="stage"
			class="absolute inset-0 flex items-center justify-center overflow-hidden"
		>
			<!--
				Adjust (#2058, #2089): the image in grid tiles (drag it on the map, or nudge it here), the
				grid's size, and everyone's starting zoom. Top left; everyone sees the changes.
			-->
			<div
				v-if="adjustingBackground && me"
				class="ophice-card ophice-z-cards absolute top-16 w-72 space-y-3 p-3 text-sm text-ink-gray-9"
				:style="{ left: 'var(--ophice-left-inset)' }"
				data-no-pan
				data-testid="background-adjust"
			>
				<template v-if="background && imageBox">
					<div class="flex items-center justify-between">
						<span class="font-medium">{{ __("Background image") }}</span>
						<Button variant="ghost" :disabled="backgroundLayout.fit" @click="setLayout({ fit: true })">
							{{ __("Fit") }}
						</Button>
					</div>
					<p class="text-xs text-ink-gray-5">
						{{ __("Drag the image on the map to move it, a corner to resize it (half tiles; Alt: free). Arrow keys: 1 px, with Shift half a tile.") }}
					</p>
					<div class="grid grid-cols-3 gap-2 text-xs">
						<label v-for="field in IMAGE_FIELDS" :key="field.key" class="block">
							<span class="text-ink-gray-6">{{ field.label }}</span>
							<div class="mt-0.5 flex items-center">
								<button type="button" class="ophice-zoom__button" :title="__('Half a tile less')" @click="nudgeImage(field.key, -0.5)">
									<FeatherIcon name="minus" class="h-3 w-3" />
								</button>
								<span class="w-9 text-center tabular-nums" :data-testid="`background-${field.key}`">{{ fmtTiles(imageBox[field.key]) }}</span>
								<button type="button" class="ophice-zoom__button" :title="__('Half a tile more')" @click="nudgeImage(field.key, 0.5)">
									<FeatherIcon name="plus" class="h-3 w-3" />
								</button>
							</div>
						</label>
					</div>
				</template>
				<div class="space-y-1.5 border-t border-outline-gray-2 pt-2" :class="{ 'border-t-0 pt-0': !background }">
					<span class="font-medium">{{ __("Grid") }}</span>
					<div class="flex items-center gap-2 text-xs">
						<label v-for="axis in GRID_AXES" :key="axis.key" class="flex items-center gap-1">
							<span class="text-ink-gray-6">{{ axis.label }}</span>
							<button type="button" class="ophice-zoom__button" :disabled="gridBusy" :title="__('One tile less')" @click="changeGrid(axis.key, -1)">
								<FeatherIcon name="minus" class="h-3 w-3" />
							</button>
							<span class="w-7 text-center tabular-nums" :data-testid="`grid-${axis.key}`">{{ me[axis.key] }}</span>
							<button type="button" class="ophice-zoom__button" :disabled="gridBusy" :title="__('One tile more')" @click="changeGrid(axis.key, 1)">
								<FeatherIcon name="plus" class="h-3 w-3" />
							</button>
						</label>
					</div>
					<Button
						v-if="background && imageBox"
						size="sm"
						variant="subtle"
						:loading="gridBusy"
						:title="__('Grows the grid to the right and down until it covers the image')"
						data-testid="grid-cover-image"
						@click="gridToImage"
					>
						{{ __("Grid to cover the image") }}
					</Button>
				</div>
				<div class="flex items-center justify-between gap-2 border-t border-outline-gray-2 pt-2 text-xs">
					<span class="text-ink-gray-6">{{ __("Starting zoom for everyone: {0} %", [Math.round((backgroundLayout.zoom || 1) * 100)]) }}</span>
					<Button size="sm" variant="ghost" :disabled="!background" data-testid="zoom-for-everyone" @click="setLayout({ zoom: Math.round(mainCam.zoom.value * 100) / 100 })">
						{{ __("Use mine") }}
					</Button>
				</div>
				<p class="text-xs text-ink-gray-5">{{ __("Everyone sees the change.") }}</p>
			</div>
			<!-- The meeting of the area I stand in (#2060), top right. -->
			<!-- Meeting view (#2061): the meeting is the big window, the map shrinks to the bottom left. -->
			<!-- The same window all along (#2075): moving it to another place in the page would restart the call. -->
			<Teleport :to="pipBody || 'body'" :disabled="!pipBody">
			<MeetingPanel
				v-if="meetingArea"
				ref="meetingPanel"
				:class="cockpitOpen ? 'ophice-z-over-cockpit' : 'ophice-z-cards'"
				:style="cockpitOpen ? { zIndex: layer('over-cockpit', 1) } : null"
				:area="meetingArea"
				:display-name="me?.full_name"
				:bounds="cockpitOpen ? viewport : view"
				:rect="cockpitOpen ? floatRect : meetingRect || defaultMeetingRect()"
				:floating="cockpitOpen"
				:pip="Boolean(pipBody)"
				:dock="cockpitOpen ? dockRects?.video : inTiles ? tileRects.video : null"
				:hue="meetingArea.color_hue"
				:limit-hint="meetingArea.jitsi_domain === 'meet.jit.si' && !(inTiles && mapBig)"
				:popped-out="poppedOut === meetingArea.name"
				:window-closed="meetingWindowClosed"
				@update:rect="(rect) => (cockpitOpen ? setFloatRect(rect) : setMeetingRect(rect))"
				@leave="leaveMeeting(true)"
				@retry-call="retryCallRoom"
				@popout="popOut"
				@bring-back="bringBack"
				@float="floatMeeting"
			/>
			</Teleport>
			<!-- What is about me, from my own chip (#2496). The chip can be in the mini map over a
			     cockpit: a menu over the cockpit (#2447), like ChatWithMenu. -->
			<StatusMenu
				v-if="statusOpen && me"
				:style="{ zIndex: layer('over-cockpit', 2) }"
				:at="statusAt"
				:right-inset="cockpitOpen ? 0 : menusCover + todayWidth"
				:me="me"
				:cockpit="personalCockpit"
				:status="me.status"
				:on-save="saveStatus"
				:auto-cockpit="autoCockpit"
				:hide-details="hideDetails"
				:name-to-guests="nameToGuests"
				:on-name-to-guests="guestsOpenFloor ? setNameToGuests : null"
				:timer-reminders="timerReminders"
				:on-timer-reminders="timer.state?.available ? setTimerReminders : null"
				:fog-lifted="fog.lifted.value"
				:on-fog-lifted="fog.on.value ? setFogLifted : null"
				@auto-cockpit="setAutoCockpit"
				@hide="setHideDetails"
				:flag="myFlag"
				:flag-look="flagLook"
				:bell="bell"
				:bell-title="bellTitle"
				@flag-place="startFlagPlacing"
				@flag-drag="onFlagDrag"
				@bell="clickBell"
				@cockpit="openPersonalCockpit"
				@close="statusOpen = false"
			>
				<!-- My day; the timer and the priorities are on the map (TimerMenu, TodayMenu). -->
				<MyAppointments />
				<MyGitlabIssues @play="playFromMyChip" />
			</StatusMenu>
			<!-- The area's chat (#2062), above the mini map. -->
			<!-- Left column: the people in the meeting huddle above its chat (#2067). -->
			<Teleport :to="pipBody || 'body'" :disabled="!pipBody">
			<div
				v-if="meetingArea && me"
				class="flex flex-col gap-2 rounded-2xl p-2"
				:class="
					cockpitOpen && dockRects?.chat
						? 'fixed'
						: pipBody
							? 'relative min-h-0 flex-1'
							: cockpitOpen
								? 'fixed shadow-2xl'
								: inTiles
									? 'ophice-z-map-overlay'
									: 'ophice-z-map-overlay absolute'
				"
				:style="{
					...(cockpitOpen && dockRects?.chat
						? dockRects.chat.hidden
							? { display: 'none' }
							: rectPx(dockRects.chat)
						: pipBody
							? {}
							: cockpitOpen
								? floatingColumnStyle
								: areaChatStyle),
					...meetingFrameStyle,
					// Over a cockpit (#2075): docked in the mini map in front of it, floating just below it.
					...(cockpitOpen && !pipBody ? { zIndex: dockRects?.chat ? layer('over-cockpit', 1) : layer('over-cockpit', -5) } : {}),
				}"
				data-testid="meeting-column"
			>
				<!-- Resize (#2414): the chat's column, by its right edge; the map and the call follow. -->
				<div
					v-if="inTiles"
					class="meeting-column-resize absolute -right-2 bottom-3 top-3 z-10 w-3 cursor-ew-resize touch-none"
					role="separator"
					aria-orientation="vertical"
					:title="__('Drag to make the chat wider or narrower')"
					data-no-pan
					data-testid="meeting-column-resize"
					@pointerdown.stop.prevent="startColumnResize"
				/>
				<!-- In the mini map the map shows who is there; the chat gets the room. -->
				<MeetingHuddle
					v-if="!(cockpitOpen && dockRects?.chat)"
					:area="meetingArea"
					:people="huddle"
					:me="me.user"
					@pick="onPersonClick"
				/>
				<!-- Guest and customer meeting areas: the guest chat, kept only for a short while (#2083). -->
				<GuestChat
					v-if="GUEST_KINDS.includes(meetingArea.kind)"
					:key="`guest-chat-${meetingArea.name}`"
					class="min-h-0 flex-1"
					:title="meetingArea.title"
					:messages="guestChat.area === meetingArea.name ? guestChat.messages : []"
					:me="me.user"
					:on-send="sendGuestChat"
				/>
				<!-- A meeting space with a Raven channel chats there. -->
				<ChannelChat
					v-else-if="meetingArea.has_channel && channelChats.spaces.value[meetingArea.name]"
					:key="`channel-${meetingArea.name}`"
					class="min-h-0 flex-1"
					docked
					:messages="channelChats.spaces.value[meetingArea.name]?.messages || []"
					:title="meetingArea.title"
					:me="me.user"
					:name-of="nameOf"
					:on-send="(text, extra) => channelChats.send(meetingArea.name, text, extra)"
					:thread="threadIn(meetingArea.name)"
					:on-reply="channelChats.reply"
					:on-react="channelChats.react"
					can-quote
					emoji-menu
					:mentionables="colleaguesOnMap"
					:hue="meetingArea.color_hue ?? null"
					@open-thread="(m) => channelChats.openThread(meetingArea.name, m)"
					@close-thread="channelChats.closeThread"
				/>
				<p v-else-if="meetingArea.has_channel" class="px-3 py-2 text-xs text-ink-gray-5" data-testid="channel-chat-no-access">
					{{ __("This space's chat is a Raven channel you cannot read.") }}
				</p>
				<AreaChat
					v-else
					:key="meetingArea.name"
					class="min-h-0 flex-1"
					:area="meetingArea"
					:me="me.user"
					:name-of="nameOf"
					:socket="socket"
				/>
			</div>
			</Teleport>
			<AreaDialog :area="areaDraft" :can-edit-map="canEditMap" :can-set-access="canSetAccess" :on-save="saveArea" :on-delete="deleteArea" @close="areaDraft = null" />
			<!-- Claiming my space (#2437): the suggested spot pulses on the map until I confirm. -->
			<div
				v-if="claimSpot"
				class="ophice-edit-bar absolute top-3 ophice-z-map-overlay flex items-center gap-2 rounded-full bg-black/75 py-1 pl-3 pr-1 text-xs text-white"
				data-testid="claim-bar"
			>
				<span>{{ claimSpot.grows ? __("Your space, where the map grows") : __("Your space, next to your team") }}</span>
				<button type="button" class="rounded-full bg-white px-3 py-0.5 font-medium text-black" data-testid="claim-confirm" :disabled="claimBusy" @click="confirmClaim">
					{{ __("Claim") }}
				</button>
				<button type="button" class="rounded-full px-2 py-0.5 text-white/80 hover:text-white" @click="claimSpot = null">{{ __("Cancel") }}</button>
			</div>
			<RoomRequestDialog :space="roomSpace" @close="roomSpace = null" @changed="refreshOffer" />
			<HistoryDialog :show="historyOpen" @close="historyOpen = false" @changed="reloadSpaces" />
			<SpaceDialog :space="spaceDraft" :sizes="spaceSizes" :cols="me?.cols || 0" :rows="me?.rows || 0" @close="spaceDraft = null" @saved="reloadSpaces" />
			<div
				v-if="editingAreas"
				class="ophice-edit-bar absolute top-3 ophice-z-map-overlay flex items-center gap-2 rounded-full bg-black/75 py-1 pl-1 pr-1 text-xs text-white"
			>
				<!-- What edit mode draws (#2436): areas inside spaces, or the spaces themselves. -->
				<div v-if="canEditMap || movableSpaces.length" class="flex rounded-full bg-white/15 p-0.5" role="radiogroup" :aria-label="__('Edit')">
					<button
						v-for="target in ['areas', 'spaces']"
						:key="target"
						type="button"
						role="radio"
						:aria-checked="editTarget === target"
						class="whitespace-nowrap rounded-full px-2 py-0.5"
						:class="editTarget === target ? 'bg-white text-black' : 'text-white/80 hover:text-white'"
						:data-testid="`edit-target-${target}`"
						@click="editTarget = target"
					>
						{{ target === "areas" ? __("Meeting areas") : __("Spaces") }}
					</button>
				</div>
				<span class="ophice-edit-hint pointer-events-none">
					{{
						editTarget === "spaces" && !canEditMap
							? __("Drag your space to other free land; its areas move along. Click it to ask for more room")
							: editTarget === "spaces"
							? __("Drag on free land to mark a space, or click for the default size; click a space to edit it; drag a space to move it")
							: __("Drag on the grid to mark a meeting area, or click corner by corner for a polygon; click an area to edit it")
					}}
				</span>
				<!-- Planned and ended areas and spaces (#2439). -->
				<button
					type="button"
					class="flex items-center gap-1 whitespace-nowrap rounded-full bg-white/15 px-2 py-0.5 hover:bg-white/25"
					data-testid="history-open"
					@click="historyOpen = true"
				>
					<FeatherIcon name="clock" class="h-3 w-3" />
					{{ __("Planned and history") }}
				</button>
			</div>
			<!--
				Burn and chat notices (#2057, #2066) sit where they happened, on the map (PM): at their
				space, or next to my chip. In the meeting view (small map) they wait at the bottom right.
			-->
			<div
				v-if="meetingArea && (noticeList.length || batchNoticeList.length)"
				class="ophice-z-cards pointer-events-none absolute bottom-3 flex flex-col items-end gap-2"
				:style="{ right: 'var(--ophice-right-inset)' }"
				data-testid="notice-stack"
			>
				<BatchNotice
					v-for="notice in batchNoticeList"
					:key="`batch-${notice.name}`"
					class="pointer-events-auto"
					:notice="notice"
					:now="clock"
					:busy="batchBusy[notice.name] || ''"
					@vote="(choice) => voteBatch(notice, choice)"
					@dismiss="dismissedBatches.add(notice.name)"
				/>
				<BurnNotice
					v-for="notice in noticeList"
					:key="notice.encounter"
					class="pointer-events-auto"
					:notice="notice"
					:now="now"
					@answer="(burn) => answerBurn(notice, burn)"
				/>
			</div>
			<!-- Placing a meeting point (PM, 2026-11-22): the next click on the map sets it. -->
			<p
				v-if="placingPin"
				class="ophice-z-map-overlay pointer-events-none absolute left-1/2 top-3 -translate-x-1/2 rounded-full bg-black/75 px-3 py-1 text-xs text-white"
				data-testid="pin-hint"
			>
				{{ __("Click on the map where you want to meet · Esc to cancel") }}
			</p>
			<!--
				Planting my flag (#2130): the next click on the map plants it. The hint is big in the
				middle (PM, 2026-11-27); once the mouse reaches it, it fades and waits small at the
				bottom left, out of the way.
			-->
			<Transition name="ophice-flag-hint">
				<div
					v-if="placingFlag && !flagHintDocked"
					class="ophice-z-map-overlay absolute left-1/2 top-1/2 flex -translate-x-1/2 -translate-y-1/2 items-center gap-4 rounded-2xl bg-black/80 px-7 py-5 text-white shadow-2xl"
					data-testid="flag-hint"
					@pointerenter="flagHintDocked = true"
				>
					<span class="h-12 w-12 flex-shrink-0"><FlagIcon :color="flagLook.color" :pattern="flagLook.pattern" /></span>
					<span class="flex flex-col gap-1">
						<span class="text-lg font-semibold">{{ __("Click on the map where your flag should stand") }}</span>
						<span class="text-sm text-white/70">{{ __("Esc to cancel") }}</span>
					</span>
				</div>
			</Transition>
			<Transition name="ophice-flag-hint">
				<p
					v-if="placingFlag && flagHintDocked"
					class="ophice-z-map-overlay pointer-events-none absolute bottom-14 rounded-full bg-black/75 px-3 py-1 text-xs text-white"
					:style="{ left: 'var(--ophice-left-inset)' }"
					data-testid="flag-hint-docked"
				>
					{{ __("Click on the map where your flag should stand · Esc to cancel") }}
				</p>
			</Transition>
			<!-- Several people selected with ⌘/Ctrl: a dialog in the middle one can drag away (PM,
			     2026-12-23). One person has all of this in the dialog at their chip. -->
			<PeopleDialog
				v-if="me && selectedUsers.length > 1 && !placingPin && !calendarPeople"
				:calendars="showsCalendars"
				:people="selectedPeople"
				:chat-users="selectedChatUsers"
				:any-on-map="selectedOnMap.length > 0"
				:opening="selectionChat.opening.value"
				@close="clearSelection()"
				@go="(mode) => goTo(selectedOnMap, mode)"
				@chat="selectionChat.open(selectedChatUsers)"
				@new-chat="selectionChat.openNew(selectedChatUsers)"
				@pin="startPinPlacing(selectedUsers)"
				@open-channel="selectionChat.openChannel"
				@calendar="calendarPeople = calendarChoice"
			/>
			<!--
				The map (#2089): a view onto a canvas that can be bigger than the window. Drag or scroll to
				look around (it bounces at the edges), Ctrl/⌘ + scroll or the buttons to zoom. In a meeting
				it is the mini map at the bottom left, with its own zoom. The canvas holds the background
				image (it may reach beyond the grid; those parts are dimmed) and the walkable grid.
				Full window, it is the map layer (#2447) without a z-index of its own: the cards inside it
				(zoom, chat, edge markers) stack with the menus by the layer scale.
			-->
			<div
				v-if="me"
				class="ophice-viewport overflow-hidden"
				:class="[
					meetingArea ? (inTiles ? 'ophice-z-map-overlay rounded-xl bg-surface-gray-2' : 'ophice-z-map-overlay absolute rounded-lg border border-outline-gray-2 bg-surface-gray-2 shadow-xl') : 'absolute inset-0',
					{ 'cursor-crosshair': placingPin || placingFlag },
				]"
				:style="viewportStyle"
				ref="viewportEl"
				data-testid="map-viewport"
				@pointerdown="onViewportDown"
				@pointermove="onViewportMove"
				@pointerleave="placingFlag && (flagAim = null)"
				@dragover="onFlagDragOver"
				@dragleave="onFlagDragLeave"
				@drop="onFlagDrop"
				@pointerup="camera().onPointerUp"
				@pointercancel="camera().onPointerUp"
				@click.capture="camera().onClickCapture"
				@click="onViewportClick"
				@contextmenu="onViewportContextMenu"
				@dblclick="onViewportDblclick"
				@wheel="onViewportWheel"
			>
			<div
				class="ophice-canvas absolute left-0 top-0"
				:class="{ 'ophice-canvas--spring': camera().springing.value, 'ophice-canvas--dragging': camera().dragging.value }"
				:style="canvasStyle"
				data-testid="map-canvas"
			>
				<BackgroundImage
					v-if="background && imageBox"
					:src="background"
					:placement="imageBox"
					:canvas="camera().canvas.value"
					:tile="tile"
				/>
			<div
				class="ophice-grid absolute"
				:class="{
					'ophice-grid--plain rounded-lg border border-outline-gray-2 bg-surface-white': !background,
					'ophice-grid--far': far,
					'ophice-grid--lines': editingAreas || adjustingBackground,
					'ophice-grid--fade': detailFade,
				}"
				:data-detail="detail"
				:style="gridStyle"
				data-testid="map-grid"
			>
				<!-- Backgrounds per space (#2433): each fills its space; the floor between shows a pattern. -->
				<img
					v-for="space in foggy ? ownImages.filter(fog.shows) : ownImages"
					:key="`bg-${space.name}`"
					:src="space.background_image"
					alt=""
					class="pointer-events-none absolute object-cover"
					:style="{ left: `${space.x * tile}px`, top: `${space.y * tile}px`, width: `${space.width * tile}px`, height: `${space.height * tile}px` }"
					data-testid="space-image"
				/>
				<FarLayer v-if="far" :spaces="shownFarTiles" :tile="tile" />
				<SpaceLayer
					v-if="!far"
					:spaces="shownSpaces"
					:tile="tile"
					:cols="me.cols"
					:rows="me.rows"
					:editing="editingAreas && editTarget === 'spaces'"
					:can-draw="canEditMap"
					:movable="movableSpaces"
					:preview="claimSpot"
					:named="spacesWithCalendar"
					:shown-calendar="calendarGroup?.user"
					@name="toggleGroupCalendar"
					@draw="drawSpace"
					@pick="(space) => (spaceDraft = { ...space })"
					@move="moveSpace"
					@ask="(space) => (roomSpace = space)"
				/>
				<AreaLayer
					v-if="!far"
					:areas="shownAreas"
					:tile="tile"
					:cols="me.cols"
					:rows="me.rows"
					:editing="editingAreas && editTarget === 'areas'"
					:middle="middle && !editingAreas"
					:active-name="meetingArea?.name || ''"
					@draw="(rect) => (areaDraft = { ...rect })"
					@pick="(area) => (areaDraft = { ...area })"
					@change="reshapeArea"
				/>
				<!-- Everyone's ToDo pile in their personal space (#2498): numbers only, under the fog. -->
				<PileLayer
					v-if="!middle && !meetingArea && !editingAreas && !adjustingBackground"
					:spaces="shownSpaces"
					:tile="tile"
					:known="fog.active.value ? fog.met.value.size : -1"
				/>
				<!-- Fog of war (#2090): over the ground I have not been to; under flags, chips and pins. -->
				<MapFog
					v-if="foggy && tile"
					:cleared="fog.cleared.value"
					:canvas="camera().canvas.value"
					:cols="me.cols"
					:rows="me.rows"
					:tile="tile"
				/>
				<!-- Flags (#2130): everyone's, my own to drag and dress. Under the chips. Not at the
				     middle level of detail (#2431), nor the perimeters. -->
				<FlagLayer
					v-if="!middle"
					:flags="shownFlags"
					:tile="tile"
					:user="me.user"
					:ghost="flagGhost"
					:menu-open="flagMenuOpen"
					:cell-from-point="cellFromPoint"
					@aim="(cell) => (flagAim = cell)"
					@drop="moveFlag"
					@menu="(open) => (flagMenuOpen = open)"
					@look="setFlagLook"
					@take-down="takeDownFlag"
				/>
				<FoundMark v-if="foundPlace" :key="foundPlace.key" :place="foundPlace" :tile="tile" />
				<!-- Perimeters (#2056): touching circles = in conversation. Below the chips, no clicks. -->
				<div
					v-for="chip in middle ? [] : perimeterList"
					:key="`perimeter-${chip.user}`"
					class="ophice-perimeter pointer-events-none absolute rounded-full"
					:class="{
						'ophice-perimeter--me': chip.mine,
						'ophice-perimeter--contact': chip.contact,
						'ophice-chip--remote': !chip.mine,
						'ophice-chip--lift': lifts[chip.user],
					}"
					:style="perimeterStyle(chip)"
					:data-testid="chip.mine ? 'my-perimeter' : 'other-perimeter'"
					:data-contact="chip.contact ? '1' : '0'"
				/>
				<div
					v-for="other in shownOthers"
					:key="other.user"
					class="ophice-chip ophice-chip--remote absolute flex cursor-pointer items-center justify-center"
					:class="{ 'ophice-chip--lift': lifts[other.user] }"
					:style="chipStyle(other)"
					:data-selected="selectedSet.has(other.user) ? '1' : undefined"
					@click="onPersonClick(other, $event)"
					@contextmenu="onChipContextMenu(other, $event)"
					:title="
						other.guest
							? __('Guest · {0}', [other.full_name])
							: other.offline
								? __('{0} (away, page closed)', [other.full_name])
								: other.full_name
					"
					data-testid="other-chip"
				>
					<!-- Middle level of detail (#2431): a dot in the person's colour; the name is the title. -->
					<span
						v-if="middle"
						class="ophice-dot"
						:class="{ 'ophice-dot--offline': other.offline, 'ophice-dot--picked': selectedSet.has(other.user) }"
						:style="{ '--ring-hue': ringHue(other.user), width: `${dotPx(tile)}px` }"
						data-testid="chip-dot"
					/>
					<template v-else>
					<span v-if="beams[other.user]" :key="beams[other.user]" class="ophice-beam" aria-hidden="true" />
					<!-- Found (PM, 2026-11-22): a glow when picked, a ring while selected. -->
					<span v-if="selectedSet.has(other.user)" class="ophice-picked" aria-hidden="true" data-testid="chip-selected" />
					<span v-if="glows[other.user]" :key="`glow-${glows[other.user]}`" class="ophice-glow" aria-hidden="true" data-testid="chip-glow" />
					<span v-if="lifts[other.user]" :key="`shadow-${lifts[other.user]}`" class="ophice-lift-shadow" aria-hidden="true" />
					<span
						:key="`chip-${beams[other.user] || 0}-${lifts[other.user] || 0}`"
						class="inline-flex"
						:class="{ 'ophice-beam-drop': beams[other.user], 'ophice-lift': lifts[other.user] }"
						:style="{ '--chip-scale': chipScale, transform: `scale(${chipScale})` }"
					>
						<ChipFigure
							:user="other.user"
							:label="other.full_name"
							:image="other.user_image"
							:moving="Boolean(other.moving)"
							:offline="Boolean(other.offline)"
							:guest="Boolean(other.guest)"
							:area-hue="other.offline ? null : areaAt(other)?.color_hue"
							:badge="other.offline ? null : cockpitOf[other.user]"
						/>
					</span>
					</template>
				</div>
				<!-- With the call (#2108) the bubble leaves the map: it sits on the stage where the user
				     last dragged it, and the map can move below it. -->
				<Teleport
					v-for="bubble in bubbleList"
					:key="bubble.user"
					to="#ophice-stage"
					:disabled="!isCallBubble(bubble)"
					defer
				>
					<EncounterBubble
						:ref="(el) => setBubbleRef(bubble.user, el)"
						:peer="bubble.peer"
						:me="me.user"
						:messages="bubble.messages"
						:loading="bubble.loading"
						:error="bubble.error"
						:sending="bubble.sending"
						:video="bubble.user === videoUser ? bubble.video : null"
						:display-name="me.full_name"
						:in-window="!!bubble.inWindow"
						:movable="isCallBubble(bubble)"
						:dragging="callDrag !== null"
						:video-width="isCallBubble(bubble) ? callLayout.videoW : 0"
						:call-starts-off="bubble.callOff"
						:me-chip="me"
						:style="{
							...(isCallBubble(bubble) ? callBubbleStyle() : bubbleStyle(bubble)),
							zIndex: zOf(`chat:${bubble.user}`),
							// Kept, not removed, at the middle level (#2431): what was typed stays.
							...(middle && !isCallBubble(bubble) ? { visibility: 'hidden' } : {}),
						}"
						data-no-pan
						@pointerdown.capture="raise(`chat:${bubble.user}`)"
						:hue="bubble.hue"
						:shared-size="bubbleSize"
						@resized="(size) => (bubbleSize = size)"
						@chat-resize-start="(at) => (pinnedBubble = { user: bubble.user, ...at })"
						@chat-resize-end="pinnedBubble = null"
						@send="(text, done) => sendMessage(bubble, text, done)"
						@close="closeBubble(bubble.user)"
						@call="openEncounterCall(bubble)"
						@move-start="startCallDrag"
						@resize-start="startCallDrag"
						@split-by="splitCallBy"
					/>
				</Teleport>
				<div
					class="ophice-chip absolute flex cursor-pointer items-center justify-center"
					:class="{ 'ophice-chip--lift': lifts[me.user] }"
					:style="chipStyle(me)"
					:title="__('{0}: click for your appointments, GitLab issues, status and settings', [me.full_name])"
					role="button"
					tabindex="0"
					data-testid="my-chip"
					@click="toggleStatus($event)"
					@keydown.enter.stop.prevent="toggleStatus($event)"
				>
					<span v-if="middle" class="ophice-dot ophice-dot--me" :style="{ '--ring-hue': ringHue(me.user), width: `${dotPx(tile, true)}px` }" data-testid="my-dot" />
					<template v-else>
					<span v-if="beams[me.user]" :key="beams[me.user]" class="ophice-beam" aria-hidden="true" data-testid="beam" />
					<span v-if="lifts[me.user]" :key="`shadow-${lifts[me.user]}`" class="ophice-lift-shadow" aria-hidden="true" />
					<span
						:key="`chip-${beams[me.user] || 0}-${lifts[me.user] || 0}`"
						class="inline-flex"
						:class="{ 'ophice-beam-drop': beams[me.user], 'ophice-lift': lifts[me.user] }"
						:data-testid="lifts[me.user] ? 'my-chip-lifted' : undefined"
						:style="{ '--chip-scale': myChipScale, transform: `scale(${myChipScale})` }"
					>
						<ChipFigure
							:user="me.user"
							:label="me.full_name"
							:image="me.user_image"
							:area-hue="areaAt(me)?.color_hue"
							:badge="cockpitOf[me.user]"
							ring
							:moving="moving"
							:jumping="jumping"
							:double-jump="doubleJumped"
							:flying="flying"
						/>
					</span>
					</template>
				</div>
				<!--
					Chat notices at their space (#2066): they pop up for a moment, then shrink to a small
					bubble on the space's top right corner; a click opens them again (PM, 2026-11-22).
					Chats I can still burn: a small flame at my chip (#2057). Whatever was clicked last is in front.
				-->
				<template v-if="!meetingArea && !middle">
					<template v-for="notice in batchNoticeList" :key="`batch-${notice.name}`">
						<!--
							Space chat notices (#2066, #2091): only when there is something to decide (messages
							that will be deleted unless saved, or my Keep/Burn vote), as a small icon at the
							space's top right. A click opens the notice above the space (PM, 2026-11-22).
						-->
						<button
							type="button"
							class="ophice-notice-icon absolute flex items-center justify-center rounded-full text-ink-white shadow-lg"
							:class="[notice.vote_until && !notice.my_vote ? 'bg-amber-600' : 'bg-surface-red-5', { 'ophice-notice-icon--new': !seenIcons.has(noticeKey(notice)) }]"
							:style="iconAtArea(notice)"
							:title="notice.vote_until && !notice.my_vote ? __('Vote on the chat of {0}', [notice.area_title]) : __('The chat of {0} will be deleted unless someone saves it', [notice.area_title])"
							data-no-pan
							data-testid="notice-icon"
							@click.stop="toggleNotice(notice)"
						>
							<FeatherIcon :name="notice.vote_until && !notice.my_vote ? 'users' : 'message-square'" class="h-3 w-3" />
						</button>
						<div
							v-if="noticeOpen[notice.name]"
							class="ophice-notice absolute"
							data-no-pan
							:style="{ ...noticeAtArea(notice), zIndex: zOf(`batch:${notice.name}`) }"
							data-testid="notice-at-area"
							@pointerdown="raise(`batch:${notice.name}`)"
						>
							<BatchNotice
								:notice="notice"
								:now="clock"
								:busy="batchBusy[notice.name] || ''"
								@vote="(choice) => voteBatch(notice, choice)"
								@dismiss="dismissedBatches.add(notice.name)"
							/>
							<button
								type="button"
								class="absolute -right-2 -top-2 flex h-6 w-6 items-center justify-center rounded-full border border-outline-gray-2 bg-surface-white text-ink-gray-6 shadow hover:text-ink-gray-9"
								:title="__('Close')"
								data-testid="notice-close"
								@click.stop="shrinkNotice(notice.name)"
							>
								<FeatherIcon name="x" class="h-3 w-3" />
							</button>
						</div>
					</template>
					<div
						v-if="noticeList.length"
						class="absolute flex flex-col gap-2"
						data-no-pan
						:style="{ ...noticeAtMe, zIndex: zOf('burn') }"
						data-testid="notice-at-me"
						@pointerdown="raise('burn')"
					>
						<BurnNotice
							v-for="notice in noticeList"
							:key="notice.encounter"
							:notice="notice"
							:now="now"
							@answer="(burn) => answerBurn(notice, burn)"
						/>
					</div>
				</template>
				<!-- Walk with the right button (#2311): the ring on the spot my chip walks to; only I see it. -->
				<div
					v-if="walkTarget"
					class="ophice-walk-ring pointer-events-none absolute"
					:style="chipStyle(walkTarget)"
					data-testid="walk-ring"
				/>
				<!-- Meeting points (PM, 2026-11-22): a bouncing pin; a click flies me there. -->
				<div
					v-for="pin in visiblePins"
					:key="`pin-${pin.by}`"
					class="ophice-pin absolute"
					:style="pinStyle(pin)"
					data-no-pan
					data-testid="meeting-pin"
				>
					<button
						type="button"
						class="ophice-pin__icon"
						:title="__('Meeting point of {0}: click to fly there', [pin.by === me.user ? __('you') : pin.by_name])"
						@click.stop="goToPin(pin)"
					>
						<FeatherIcon name="map-pin" class="h-full w-full" />
					</button>
					<span class="ophice-pin__label">
						{{ pin.by === me.user ? __("Your meeting point") : __("Meeting point · {0}", [pin.by_name]) }}
						<button
							v-if="pin.by === me.user"
							type="button"
							class="ml-1 rounded-full px-1 hover:bg-white/20"
							:title="__('Remove the meeting point, for everyone')"
							data-testid="meeting-pin-remove"
							@click.stop="removePin()"
						>×</button>
					</span>
				</div>
				<!-- Statuses float above their chips, under the chat bubbles. -->
				<StatusTag
					v-for="chip in middle ? [] : statusChips"
					:key="`status-${chip.user}`"
					:status="chip.status"
					:now="clock"
					:style="tagStyle(chip)"
					:class="{ 'ophice-chip--remote': chip.user !== me.user, 'ophice-chip--lift': lifts[chip.user] }"
				/>
			</div>
				<!-- Adjust (#2089): the image's outline with move and resize handles, on top of everything. -->
				<BackgroundImage
					v-if="adjustingBackground && background && imageBox"
					frame
					:src="background"
					:placement="imageBox"
					:canvas="camera().canvas.value"
					:tile="tile"
					:ratio="backgroundRatio"
					@change="(place) => setLayout({ fit: false, ...place })"
				/>
			</div>
			<!--
				Off the visible map (PM, 2026-11-22, 2026-11-23): a marker at the edge for everyone, in
				their direction, smaller the farther away; the selected and meeting points glow. A click
				on a person opens the same menu as on their chip; on a meeting point it looks there.
			-->
			<div class="ophice-edges absolute left-0 top-0">
				<div
					v-for="marker in edgeMarkers"
					:key="marker.key"
					class="ophice-edge-at absolute"
					:style="{ left: `${marker.spot.x}px`, top: `${marker.spot.y}px`, transform: `scale(${marker.scale})`, '--level': marker.level }"
				>
					<button
						type="button"
						class="ophice-edge"
						:class="{ 'ophice-edge--pin': marker.kind === 'pin', 'ophice-edge--picked': marker.picked }"
						:style="{ '--pin-hue': marker.hue, '--ring-hue': marker.person ? ringHue(marker.person.user) : 0 }"
						:title="marker.title"
						:data-scale="marker.scale.toFixed(2)"
						data-no-pan
						data-testid="edge-marker"
						@click.stop="onEdgeMarker(marker, $event)"
					>
						<span class="ophice-edge__arrow" :style="{ transform: `rotate(${marker.spot.angle}deg)` }" aria-hidden="true" />
						<span class="ophice-edge__face">
							<FeatherIcon v-if="marker.kind === 'pin'" name="map-pin" class="h-4 w-4" />
							<UserAvatar
								v-else
								:name="marker.person.user"
								:label="marker.person.full_name"
								:image="marker.person.user_image"
								size="sm"
							/>
						</span>
					</button>
				</div>
			</div>
			<!-- A small map switches on a double click (#2091); a faint hint says so. -->
			<div
				v-if="inTiles"
				class="ophice-switch-hint ophice-z-map-overlay pointer-events-none absolute inset-x-0 bottom-2 text-center"
				data-testid="map-switch-hint"
			>
				{{ mapBig ? SWITCH_BACK_HINT : SWITCH_HINT }}
			</div>
			<ChannelChat
				v-if="me && !meetingArea && iAmInChannelSpace && channelOpen === myChannelSpace?.name"
				:ref="cardInsets.track('channel-chat', 'auto')"
				:messages="shownMessages"
				:title="shownTitle"
				:me="me.user"
				:name-of="nameOf"
				:people="peopleHere"
				:people-label="__('Here now')"
				:covered-right="menusCover"
				:raven-url="shownChannel?.url || ''"
				:on-send="sendToChannel"
				:thread="threadIn(myChannelSpace?.name)"
				:on-reply="channelChats.reply"
				:on-react="channelChats.react"
				can-quote
				emoji-menu
				:mentionables="colleaguesOnMap"
				:focus-token="channelFocus"
				:hue="myChannelSpace?.color_hue ?? null"
				@close="closeChannelChat"
				@pick="onChatPersonClick"
				@open-thread="(m) => channelChats.openThread(myChannelSpace.name, m)"
				@close-thread="channelChats.closeThread"
			/>
			<!-- The chat with the people selected (#2467), bottom right until dragged. -->
			<ChannelChat
				v-if="me && selectionChat.chat.value"
				:key="selectionChat.chat.value.channel"
				:messages="selectionChat.chat.value.messages"
				:title="selectionChat.chat.value.label"
				:people="selectionChat.chat.value.people.map(chatPerson)"
				:people-label="__('In this chat')"
				:covered-right="menusCover"
				:raven-url="selectionChat.chat.value.url"
				:me="me.user"
				:name-of="nameOf"
				:on-send="selectionChat.send"
				:thread="selectionChat.thread.value"
				:on-reply="selectionChat.reply"
				:on-react="selectionChat.react"
				can-quote
				emoji-menu
				:mentionables="selectionChat.chat.value.people.map(chatPerson)"
				:focus-token="selectionChat.focusToken.value"
				:placeholder="__('Write to {0}… (Enter)', [selectionChat.chat.value.label])"
				corner="right"
				storage-key="selection_chat"
				data-testid="selection-chat-box"
				@close="selectionChat.close"
				@pick="onChatPersonClick"
				@open-thread="selectionChat.openThread"
				@close-thread="selectionChat.closeThread"
			/>
			<!-- Zoom (#2089): per person, remembered in this browser. -->
			<div
				class="ophice-z-cards pointer-events-none absolute flex items-stretch gap-2 text-xs"
				:class="meetingArea ? 'right-1.5 top-1.5' : 'bottom-3'"
				:style="meetingArea ? null : { left: 'var(--ophice-left-inset)' }"
				:ref="meetingArea ? null : cardInsets.track('zoom', 'bottom')"
			>
				<div class="ophice-zoom ophice-card pointer-events-auto flex items-center gap-0.5 p-0.5" data-no-pan data-testid="map-zoom">
					<button type="button" class="ophice-zoom__button" :title="__('Zoom out')" data-testid="zoom-out" @click="camera().zoomBy(1 / 1.25)">
						<FeatherIcon name="minus" class="h-3.5 w-3.5" />
					</button>
					<span class="w-10 text-center tabular-nums text-ink-gray-7" data-testid="zoom-level">{{ Math.round(camera().zoom.value * 100) }} %</span>
					<button type="button" class="ophice-zoom__button" :title="__('Zoom in')" data-testid="zoom-in" @click="camera().zoomBy(1.25)">
						<FeatherIcon name="plus" class="h-3.5 w-3.5" />
					</button>
					<button
						type="button"
						class="ophice-zoom__button px-1.5"
						:title="background && !meetingArea ? __('Show the whole image') : __('Show the whole grid')"
						data-testid="zoom-fit"
						@click="camera().fit(me.x, me.y)"
					>
						{{ __("Fit") }}
					</button>
				</div>
				<!-- Standing in the space of a team or department with a calendar (#2482). -->
				<button
					v-if="spaceCalendar && !meetingArea"
					type="button"
					class="ophice-card pointer-events-auto flex min-w-0 max-w-64 items-center gap-1.5 px-2.5 text-ink-gray-9 hover:bg-surface-gray-2"
					:class="{ 'ring-2 ring-outline-gray-4': calendarGroup?.user === spaceCalendar.user }"
					:aria-pressed="calendarGroup?.user === spaceCalendar.user"
					:title="__('Calendar of {0}', [spaceCalendar.full_name])"
					data-no-pan
					data-testid="space-calendar"
					@click="toggleGroupCalendar(spaceCalendar, $event.currentTarget)"
				>
					<FeatherIcon name="calendar" class="h-3.5 w-3.5 flex-none text-ink-gray-6" />
					<span class="flex-none">{{ __("Calendar") }}</span>
					<span class="truncate text-ink-gray-6">{{ spaceCalendar.full_name }}</span>
				</button>
			</div>
			</div>
			<div v-else-if="error" class="text-sm text-ink-red-4">{{ error }}</div>
		</div>
		<!-- The menus at the right (#2496): cockpits, map tools, view. They float over the map (#2447):
		     folding or moving one never moves it. -->
		<OphiceMenus
			v-if="me"
			:sizes="menuSizes"
			:docked="inTiles"
			:on-card="onMenuCard"
			:cockpits="barCockpits"
			:open-route="openRoute"
			:ui-scale="uiScale"
			:scales="UI_SCALES"
			:can-edit-map="canEditMap"
			:can-build="buildableSpaces.length > 0"
			:can-claim="canClaimSpace && !claimSpot"
			:editing-areas="editingAreas"
			:adjusting-background="adjustingBackground"
			:has-background="Boolean(background)"
			:background-busy="backgroundBusy"
			:debug-options="debugOptions"
			@size="setMenuSize"
			@open="openCockpit"
			@text-step="stepUiScale"
			@text-reset="setUiScale(1)"
			@areas="editingAreas = !editingAreas"
			@claim="startClaim"
			@background="backgroundInput?.click()"
			@adjust="adjustingBackground = !adjustingBackground"
			@remove-background="removeBackground"
		>
			<!-- My timer and today's priorities (#2489), always in view, one menu each (PM, 2026-12-24). -->
			<template #first>
				<TimerMenu ref="timerMenu" :size="menuSizes.timer" :docked="inTiles" :on-card="firstCard.timer" :remind="timerReminders" :status="me?.status" :offer="placeOffer" @started="rememberProject" @size="(size) => setMenuSize('timer', size)" />
				<TodayMenu ref="todayMenu" :size="menuSizes.today" :docked="inTiles" :on-card="firstCard.today" @size="(size) => setMenuSize('today', size)" @play="(preset) => timerMenu?.startFor(preset)" />
			</template>
		</OphiceMenus>
		<!-- Over an open cockpit (#2074): the office small, with pings and quick replies. -->
		<MiniMap
			v-if="cockpitOpen && me"
			:cols="me.cols"
			:rows="me.rows"
			:me="me"
			:others="shownOthers"
			:areas="shownAreas"
			:fog="fog.active.value ? fog.cleared.value : null"
			:background="background"
			:background-layout="backgroundLayout"
			:background-ratio="backgroundRatio"
			:pings="pings"
			:notice-count="burnQuestions.length + batchNoticeList.length"
			:meeting="Boolean(meetingArea)"
			:float-target="pipBody"
			@slots="(slots) => (dockRects = slots)"
			@keys-back="giveKeysToCockpit"
			@float="floatAll"
			@fullscreen="emit('back-to-map')"
			@reply="quickReply"
			@open-chat="openFromPing"
			@dismiss="(ping) => dropPing(ping.id)"
			@send="sendFromPing"
		/>
		<GuestInviteMenu
			v-if="guestInvite"
			:key="guestInvite.guest.user"
			:guest="guestInvite.guest"
			:at="guestInvite.at"
			:on-map="isOnMap(guestInvite.guest.user)"
			:style="{ zIndex: layer('over-cockpit', 2) }"
			@close="guestInvite = null"
			@dismiss="clearSelection"
			@go="goToGuest"
		/>
		<ChatWithMenu
			v-if="chatWith"
			:key="chatWith.person.user"
			:person="chatWith.person"
			:at="chatWith.at"
			:on-map="isOnMap(chatWith.person.user)"
			:flag="flagOf(chatWith.person.user)"
			:style="{ zIndex: layer('over-cockpit', 2) }"
			@close="chatWith = null"
			@dismiss="clearSelection"
			@go="(mode) => goTo([chatWith.person.user], mode)"
			@flag="(mode) => goToFlag(chatWith.person.user, mode)"
			@pin="startPinPlacing([chatWith.person.user])"
			@open-dm="selectionChat.open([chatWith.person.user])"
			@new-chat="selectionChat.openNew([chatWith.person.user])"
			:calendars="showsCalendars"
			@open-channel="selectionChat.openChannel"
			@open-calendar="calendarPeople = calendarChoice"
		/>
		<!-- The calendars of the people selected (#2481). -->
		<CalendarCard
			v-if="calendarPeople && me"
			:people="calendarsShown"
			:more="calendarsLeftOut"
			:beside="calendarBeside"
			:style="{ zIndex: layer('over-cockpit', 1) }"
			@close="closeCalendars"
			@remove="dropCalendar"
		/>
	</div>
</template>

<script setup>
import { computed, defineAsyncComponent, getCurrentInstance, inject, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from "vue"
import { Button, call, FeatherIcon, toast } from "frappe-ui"
import ChipFigure from "../components/ChipFigure.vue"
import EncounterBubble from "../components/EncounterBubble.vue"
import BurnNotice from "../components/BurnNotice.vue"
import BatchNotice from "../components/BatchNotice.vue"
import OphiceMenus from "../components/OphiceMenus.vue"
import GuestChat from "../components/GuestChat.vue"
import GuestInviteMenu from "../components/GuestInviteMenu.vue"
import MiniMap from "../components/MiniMap.vue"
import BackgroundImage from "../components/BackgroundImage.vue"
import { useMapCamera } from "../composables/useMapCamera.js"
import { useCardInsets } from "../composables/useCardInsets.js"
import { visibleRect } from "../utils/cardInsets.js"
import { MAX_PEOPLE } from "@spa/calendar/people.js"
import { layer } from "../utils/ophiceLayers.js"
import { meetingPlaces } from "../utils/meetingPlaces.js"
import { atTile, chipPx, detailLevel, dotPx, imagePlacement, spaceImages } from "../utils/ophiceView.js"
import FarLayer from "../components/FarLayer.vue"
import MapFog from "../components/MapFog.vue"
import { useFog } from "../composables/useFog.js"
import { covered, inLoaded, visibleTiles } from "../utils/ophiceRegions.js"
import { contains } from "../utils/ophiceShapes.js"
import { inWall, throughWalls } from "../utils/ophiceWalls.js"
import { myZone } from "../utils/ophiceTime.js"
import { ringHue } from "../utils/ophiceColor.js"
import { openFloatingWindow } from "../utils/pip.js"
import { dropSpotOutside } from "../utils/ophiceDrop.js"
import { areaUnder, isTyping, isWalkKey, walkedOut } from "../utils/ophiceWalkOut.js"
import { opensSearch, zoomToShow } from "../utils/mapSearch.js"
import { readBubbleSize } from "../utils/bubbleSize.js"
import { slideOff } from "../utils/ophiceStep.js"
import { edgeOrigin, edgeSpot, isInside, lineUpAtEdge, stackAtEdge } from "../utils/edgeMarkers.js"
import { clampSpot, isDoubleClick, keepsContextMenu, spotAt, walkGesture, walkStep } from "../utils/ophiceWalk.js"
import { bellState, createEncounterAlert } from "../utils/encounterAlert.js"
import {
	CALL_DEFAULT,
	callBox,
	encounterCallWindowName,
	encounterOpening,
	jitsiCallUrl,
	joinCallFailure,
	resizeCall,
	splitCall,
} from "../utils/ophiceCall.js"
import { DEFAULT_ENCOUNTER_DELAY, encounterDelayMs, stopTimer } from "../utils/ophiceStop.js"
import MeetingHuddle from "../components/MeetingHuddle.vue"
import AreaLayer from "../components/AreaLayer.vue"
import FlagLayer from "../components/FlagLayer.vue"
import FlagIcon from "../components/FlagIcon.vue"
import { cellAt, flagBlocked } from "../utils/ophiceFlag.js"
import AreaDialog from "../components/AreaDialog.vue"
import SpaceDialog from "../components/SpaceDialog.vue"
import RoomRequestDialog from "../components/RoomRequestDialog.vue"
import HistoryDialog from "../components/HistoryDialog.vue"
import PileLayer from "../components/PileLayer.vue"
import SpaceLayer from "../components/SpaceLayer.vue"
import { calendarHere, namedSpaces, toggled } from "../utils/spaceCalendars.js"
import { placeDefault } from "../utils/ophiceSpaces.js"
import { timerPreset } from "../utils/today.js"
import { meetingSizes } from "../utils/menuSizes.js"
import MeetingPanel from "../components/MeetingPanel.vue"
import AreaChat from "../components/AreaChat.vue"
import FoundMark from "../components/FoundMark.vue"
import MapSearch from "../components/MapSearch.vue"
import ChatWithMenu from "../components/ChatWithMenu.vue"
import UserAvatar from "@spa/components/UserAvatar.vue"
import StatusTag from "../components/StatusTag.vue"
import ChannelChat from "@spa/components/ChannelChat.vue"
import PeopleDialog from "../components/PeopleDialog.vue"
import { useChannelSpaces } from "../composables/useChannelSpaces.js"
import { useSelectionChat } from "../composables/useSelectionChat.js"
import { usePlaceTimesheet } from "../composables/usePlaceTimesheet.js"
import StatusMenu from "../components/StatusMenu.vue"
import MyAppointments from "../components/MyAppointments.vue"
import MyGitlabIssues from "../components/MyGitlabIssues.vue"
import TimerMenu from "../components/TimerMenu.vue"
import TodayMenu from "../components/TodayMenu.vue"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { mountPhriend } from "@spa/phriend.js"
import { timer } from "@spa/timerStore.js"
import router from "../router.js"

const props = defineProps({
	/** A cockpit is in front (#2073): the keyboard belongs to it, the chip stands still. */
	cockpitOpen: { type: Boolean, default: false },
	/** The cockpit loaded in the frame, e.g. "/sales-cockpit" (a dot in the shortcut bar). */
	openRoute: { type: String, default: "" },
})
const emit = defineEmits(["open-cockpit", "back-to-map"])
// Served by Frappe, not bundled.
const OPHICE_ICON = "/assets/phamos/manifest/ophice-icon-192.png"

// The cockpit someone is in (#2065), as a small icon on their chip (#2073): from the people
// list, so only for those who show their details.
const cockpitOf = computed(() => {
	const map = {}
	for (const person of people.value) {
		if (person.online && person.cockpit?.logo) map[person.user] = person.cockpit
	}
	return map
})

// The cockpits for the shortcut bar (#2073), Personal Cockpit first.
const cockpits = ref([])
async function loadCockpits() {
	try {
		cockpits.value = (await call(`${API}.get_cockpits`)) || []
	} catch {
		cockpits.value = []
	}
}

// A cockpit with its own space on the map is reached there, so it leaves the shortcut bar
// (PM, 2026-11-22). The full list stays: stopping in a space still checks it. A space still under
// the fog (#2090) is no way in yet: until I find it, its cockpit stays in the bar.
const barCockpits = computed(() => {
	const placed = new Set(areas.value.filter((a) => a.kind === "Cockpit" && a.cockpit && fog.shows(a)).map((a) => a.cockpit))
	return cockpits.value.filter((c) => !placed.has(c.route))
})

// For the dialog on my own chip (#2490); also when it has a space on the map.
const personalCockpit = computed(() => cockpits.value.find((c) => c.route === "/personal-cockpit") || null)
function openPersonalCockpit(cockpit) {
	statusOpen.value = false
	openCockpit(cockpit)
}
const timerMenu = ref(null)
const todayMenu = ref(null)
/** Play in the dialog on my own chip (#2492): the start form opens in the timer's menu, where I see it. */
function playFromMyChip(item) {
	statusOpen.value = false
	if (props.cockpitOpen) emit("back-to-map")
	timerMenu.value?.startFor(timerPreset(item))
}

// Positions are in tile units (floats): the grid is drawn, but movement is free.
const DIRECTIONS = {
	arrowup: [0, -1],
	w: [0, -1],
	arrowdown: [0, 1],
	s: [0, 1],
	arrowleft: [-1, 0],
	a: [-1, 0],
	arrowright: [1, 0],
	d: [1, 0],
}
const SPEED = 6.6 // tiles per second (10% up on 6, PM 2026-11-21)
const SHIFT_SPEED = 16.5
// Chips walk over each other (#2356), but don't come to rest closer than this (one chip is 0.8 tiles wide).
const MIN_DISTANCE = 0.8
const SAVE_AFTER_MS = 400
const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
// A quick tap (pressed and released before the next frame) still moves this long.
const TAP_SECONDS = 0.05
// The avatar is drawn at 40px and scaled to the tile.
const AVATAR_PX = 40
// Presence (#2055): a heartbeat keeps my chip on everyone's grid; moves go out at most this often.
const HEARTBEAT_MS = 10000
const SEND_MOVE_EVERY_MS = 120
// Another chip's legs kick until this long after its last move arrived.
const REMOTE_MOVING_MS = 250
const API = "phamos.api.ophice"
// Spaces with a meeting (#2060, #2081): stop inside and you join it.
const MEETING_KINDS = ["Meeting", "Guest", "Customer meeting", "Cockpit"]
// Guest kinds have the guest chat (#2083); the others the area chat.
const GUEST_KINDS = ["Guest", "Customer meeting"]
// Encounters (#2056): closer than this (centres, tiles) opens the chat; farther than the second
// closes it again, so standing right at the edge does not flicker.
// Each chip's perimeter has half the encounter distance as radius: two touching circles = in range.
const ENCOUNTER_DISTANCE = 2
const PART_DISTANCE = 2.4
const PERIMETER_RADIUS = ENCOUNTER_DISTANCE / 2
const BUBBLE_WIDTH = 288
// The 1:1 chat's size once resized (#2414); the bubble reports every change.
const bubbleSize = ref(readBubbleSize())

// The cockpit's realtime socket (as in useUserRealtime); without it Ophice still works alone.
const instance = getCurrentInstance()
const socket = instance?.appContext.config.globalProperties.$socket || inject("$socket", null)

const stage = ref(null)
const me = ref(null)
const others = ref([])
// Drives the kicking legs of my chip.
const moving = ref(false)
const error = ref("")
// The map's stage: the whole window (#2447).
const view = reactive({ width: 0, height: 0 })
// What the floating cards cover of it (#2449): the big map centres in the rest.
const cardInsets = useCardInsets(() => view)

// The largest square tile that fits the whole grid into the page; in a meeting (#2061) into
// the mini map at the bottom left.
const MINI_SHARE = 0.3
const MINI_MIN = 260
const MINI_MAX = 440
const STAGE_PAD = 16
// The floating cards (#2447): their gap to the window's edge, the folded strip and the open width.
const CARD_GAP_PX = 12
const SIDE_STRIP_PX = 64
// The chat's column in a meeting can be made wider or narrower (#2414), remembered in this browser;
// it keeps room for the call.
const COLUMN_KEY = "phamos_ophice_meeting_column"
const COLUMN_MAX_SHARE = 0.6
function readColumnWidth() {
	// Storage may be blocked (privacy mode): then the column just starts at its default width.
	try {
		const value = Number(localStorage.getItem(COLUMN_KEY))
		return Number.isFinite(value) && value > 0 ? value : null
	} catch {
		return null
	}
}
const columnWidth = ref(readColumnWidth())
const miniWidth = computed(() =>
	columnWidth.value
		? Math.round(Math.max(MINI_MIN, Math.min(view.width * COLUMN_MAX_SHARE, columnWidth.value)))
		: Math.max(MINI_MIN, Math.min(MINI_MAX, view.width * MINI_SHARE))
)
let columnFrom = null
// The handle holds the pointer while dragging: over the call's iframe the page would otherwise
// get no pointermove or pointerup, and the drag would stick (review of !1595). A cancelled pointer
// or a lost capture ends it as well.
let columnHandle = null
function startColumnResize(event) {
	if (event.button !== 0) return
	columnFrom = { x: event.clientX, width: miniWidth.value }
	columnHandle = event.currentTarget
	try {
		columnHandle?.setPointerCapture?.(event.pointerId)
	} catch {
		// No capture (old browser): the window listeners still work outside the iframe.
	}
	window.addEventListener("pointermove", onColumnResize)
	window.addEventListener("pointerup", endColumnResize)
	window.addEventListener("pointercancel", endColumnResize)
	columnHandle?.addEventListener("lostpointercapture", endColumnResize)
}
function onColumnResize(event) {
	columnWidth.value = columnFrom.width + event.clientX - columnFrom.x
}
function endColumnResize() {
	if (!columnFrom) return
	columnFrom = null
	window.removeEventListener("pointermove", onColumnResize)
	window.removeEventListener("pointerup", endColumnResize)
	window.removeEventListener("pointercancel", endColumnResize)
	columnHandle?.removeEventListener("lostpointercapture", endColumnResize)
	columnHandle = null
	columnWidth.value = miniWidth.value
	try {
		localStorage.setItem(COLUMN_KEY, String(columnWidth.value))
	} catch {
		// Not remembered: the width holds until the page reloads.
	}
}
onBeforeUnmount(endColumnResize)
// `tile` and the cameras are set up below, once the background settings exist (#2089).

// Where the meeting window sits, as shares of the stage (they follow the window size); the
// user's own placement is kept in this browser.
const MEETING_RECT_KEY = "phamos_ophice_meeting_rect"
function defaultMeetingRect() {
	const width = view.width || 1200
	const height = view.height || 800
	const left = miniWidth.value + STAGE_PAD * 2
	return {
		x: left / width,
		y: STAGE_PAD / height,
		w: (width - left - STAGE_PAD) / width,
		h: (height - STAGE_PAD * 2) / height,
	}
}
function storedMeetingRect() {
	try {
		const rect = JSON.parse(localStorage.getItem(MEETING_RECT_KEY) || "null")
		const ok = rect && ["x", "y", "w", "h"].every((k) => Number.isFinite(rect[k]) && rect[k] >= 0 && rect[k] <= 1)
		return ok ? rect : null
	} catch {
		return null
	}
}
const meetingRect = ref(storedMeetingRect())
const meetingPanel = ref(null)
function setMeetingRect(rect) {
	meetingRect.value = rect
	try {
		localStorage.setItem(MEETING_RECT_KEY, JSON.stringify(rect))
	} catch {
		// private window: the placement lasts until the reload
	}
}
const chipScale = computed(() => chipPx(tile.value) / AVATAR_PX)
const myChipScale = computed(() => chipPx(tile.value, true) / AVATAR_PX)

// The walkable grid inside the canvas: its tile (0,0) sits at the camera's origin.
const gridStyle = computed(() => ({
	left: `${camera().origin.value.x}px`,
	top: `${camera().origin.value.y}px`,
	width: `${tile.value * me.value.cols}px`,
	height: `${tile.value * me.value.rows}px`,
	"--tile": `${tile.value}px`,
}))
const canvasStyle = computed(() => ({
	width: `${camera().size.value.width}px`,
	height: `${camera().size.value.height}px`,
	transform: camera().transform.value,
}))
const viewportStyle = computed(() =>
	meetingArea.value
		? tileRects.value?.map
			? { ...rectStyle(tileRects.value.map), ...meetingFrameStyle.value }
			: { left: `${STAGE_PAD}px`, bottom: `${STAGE_PAD}px`, width: `${miniView.value.width}px`, height: `${miniView.value.height}px` }
		: {}
)

// Adjust panel (#2089): the image's place and width in tiles, nudged in half tiles.
const IMAGE_FIELDS = [
	{ key: "width", label: __("Width") },
	{ key: "left", label: __("Left") },
	{ key: "top", label: __("Top") },
]
const GRID_AXES = [
	{ key: "cols", label: __("Across") },
	{ key: "rows", label: __("Down") },
]
const gridBusy = ref(false)

function fmtTiles(value) {
	return Math.round((value || 0) * 100) / 100
}

/** Move the image (left/top) or change its width by `by` tiles; the width keeps the ratio. */
function nudgeImage(key, by) {
	const box = imageBox.value
	if (!box) return
	const next = { left: box.left, top: box.top, width: box.width }
	next[key] = Math.round((next[key] + by) * 1000) / 1000
	if (key === "width") next.width = Math.max(5, next.width)
	setLayout({ fit: false, ...next })
}

async function setGrid(cols, rows) {
	gridBusy.value = true
	try {
		const size = await call(`${API}.set_grid`, { cols, rows })
		me.value.cols = size.cols
		me.value.rows = size.rows
		moveTo(me.value.x, me.value.y)
	} catch (e) {
		notify.error(errorText(e) || __("The grid could not be changed."))
	} finally {
		gridBusy.value = false
	}
}

function changeGrid(key, by) {
	const size = { cols: me.value.cols, rows: me.value.rows }
	size[key] += by
	setGrid(size.cols, size.rows)
}

/** Grow the grid right and down until it covers the image (it starts at the grid's corner). */
function gridToImage() {
	const box = imageBox.value
	if (!box) return
	setGrid(Math.max(me.value.cols, Math.ceil(box.left + box.width)), Math.max(me.value.rows, Math.ceil(box.top + box.height)))
}

// Where the background lies, in grid tiles (null without one).
const backgroundRatio = ref(0)
const imageBox = computed(() =>
	background.value && me.value
		? imagePlacement(backgroundLayout.value, backgroundRatio.value, me.value.cols, me.value.rows)
		: null
)

/** A press on the map pans it (after a few px), unless a tool or a panel owns the press. */
function onViewportDown(event) {
	// Menus unfolded over the map in a narrow window fold back (#2447).
	foldNarrowMenus()
	rightDown = event.button === 2 ? { x: event.clientX, y: event.clientY } : null
	if (editingAreas.value || adjustingBackground.value) return
	if (event.target.closest?.("[data-no-pan], button:not([data-pans]), a, input, textarea, select")) {
		// A finger on a chip does not pan, but it can pinch with a second finger (#2213).
		camera().onChipPointerDown(event)
		return
	}
	camera().onPointerDown(event)
}

/** A double click on the map in a meeting: the map big, or back to the standard view (#2091). */
function onViewportDblclick(event) {
	if (!inTiles.value || event.target.closest?.("[data-no-pan]")) return
	mapBig.value = !mapBig.value
	nextTick(() => me.value && miniCam.place(me.value.x, me.value.y))
}
// "Double-click to switch" on small maps; "double-tap" on touch screens.
const COARSE = window.matchMedia?.("(pointer: coarse)").matches
const SWITCH_HINT = COARSE ? __("Double-tap to switch") : __("Double-click to switch")
const SWITCH_BACK_HINT = COARSE ? __("Double-tap for the meeting view") : __("Double-click for the meeting view")

/** Scroll pans, Ctrl/⌘ + scroll zooms; not inside a scrolling panel (a chat) over the map. */
function onViewportWheel(event) {
	if (event.target.closest?.("[data-no-pan]") && !(event.ctrlKey || event.metaKey)) return
	event.preventDefault()
	camera().onWheel(event)
}

// --- Background image (one for everyone, anyone may change it).

const background = ref("")
const FITTED = { fit: true, left: 0, top: 0, width: 40, zoom: 1 }
const backgroundLayout = ref({ ...FITTED })

// The map's camera (#2089): the big map fills the stage, in a meeting the mini map sits at the
// bottom left; each has its own zoom, remembered in this browser.
const gridSize = () => ({ cols: me.value?.cols || 40, rows: me.value?.rows || 25 })
// --- Meeting view (#2061, #2091): fixed places. The chat top left, the map bottom left, the call
// big on the right. A double click on the map swaps it with the call (the map big), another one
// brings the standard view back (PM, 2026-11-22). The call's frame is never moved in the page
// (that would restart it): everything lies at fixed window px.
const mapBig = ref(false)
const inTiles = computed(() => Boolean(meetingArea.value && !props.cockpitOpen && !pipBody.value && view.width))
// The places themselves, without asking whether a meeting is on: the mini map's camera reads them
// while the page is still being set up.
// Measured from the window's edge (#2447); the call keeps clear of the menus as strips.
const fixedPlaces = computed(() =>
	meetingPlaces(view, {
		...gridSize(),
		leftW: miniWidth.value,
		mapBig: mapBig.value,
		pad: STAGE_PAD,
		right: SIDE_STRIP_PX + CARD_GAP_PX,
	})
)
const tileRects = computed(() => (inTiles.value ? fixedPlaces.value : null))
const rectStyle = (r) => ({ position: "fixed", left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` })

// The map's tile in a meeting is its camera's view.
const miniView = computed(() => {
	const r = fixedPlaces.value.map
	return { width: Math.max(0, r.width), height: Math.max(0, r.height) }
})
// The spot suggested for my own space (#2437), or null. Up here as the camera reads it: the spot can
// lie where the map only grows once I confirm, and the camera must reach it before.
const claimSpot = ref(null)
const claimGrid = () => {
	const { cols, rows } = gridSize()
	return { cols: Math.max(cols, claimSpot.value?.cols || 0), rows: Math.max(rows, claimSpot.value?.rows || 0) }
}
const mainCam = useMapCamera({
	view,
	grid: claimGrid,
	image: () => imageBox.value,
	// A new key (#2139): zooms remembered before counted from the whole grid, not the image.
	storageKey: "phamos_ophice_zoom_image",
	startZoom: () => backgroundLayout.value?.zoom || 1,
	minTile: 8,
	// Zoomed out (#2431): small enough that a 120 × 80 grid fits a phone.
	floorTile: 2,
	// Zoom 1 fills the window's height with the map, which is the image (#2224, #2139).
	fillHeight: true,
	// Centring keeps things out from under the cards (#2449). The ResizeObserver keeps these
	// current; following my chip reads them on every step, so no layout read here.
	insets: () => cardInsets.insets,
	// Zooming out goes on until the whole world fits the window (#2431).
	fitWorld: true,
})
const miniCam = useMapCamera({
	view: () => miniView.value,
	grid: gridSize,
	image: () => imageBox.value,
	storageKey: "phamos_ophice_zoom_mini",
	pad: 0,
})
const camera = () => (meetingArea.value ? miniCam : mainCam)
const tile = computed(() => (me.value ? camera().tile.value : 0))
// Levels of detail (#2431, #2421 Decision 3): zoomed out past the standard view with small tiles,
// the map draws less: chips as dots, spaces as outlines with names, no flags, bubbles or notices.
// Not before my chip is there: the camera needs meetingArea, declared further down.
const detail = computed(() => (me.value ? detailLevel(tile.value, camera().zoom.value) : "close"))
// The far level (#2433) keeps the middle level's simplifications and draws one tile per space.
const far = computed(() => detail.value === "far" && !editingAreas.value)
const middle = computed(() => detail.value !== "close")
const ownImages = computed(() => spaceImages(spaces.value))
// One small summary per space, fetched only at the far level: no areas or chips (#2433). Where
// and what the spaces are comes live from `spaces`; only the head count waits for the summary.
const farSpaces = ref([])
const farTiles = computed(() => {
	const people = Object.fromEntries(farSpaces.value.map((s) => [s.name, s.people]))
	return spaces.value.map((s) => ({
		...s,
		owners: (s.owners || []).map((o) => o.full_name || o.user),
		people: people[s.name] || 0,
	}))
})
let farTimer = null
async function loadFar() {
	try {
		farSpaces.value = (await call("phamos.api.ophice_spaces.far_summary")) || []
	} catch {
		// Next round.
	}
}
watch(far, (on) => {
	clearInterval(farTimer)
	farTimer = null
	if (on) {
		loadFar()
		farTimer = setInterval(loadFar, 30000)
	}
})
onBeforeUnmount(() => clearInterval(farTimer))
// Switching levels fades the map in (150 ms; not with reduced motion, see the CSS). The map does
// not move: only what is drawn on it changes.
const detailFade = ref(false)
let detailFadeTimer = null
let detailFadeFrame = 0
watch(detail, () => {
	detailFade.value = false
	clearTimeout(detailFadeTimer)
	cancelAnimationFrame(detailFadeFrame)
	detailFadeFrame = requestAnimationFrame(() => {
		detailFade.value = true
		detailFadeTimer = setTimeout(() => (detailFade.value = false), 200)
	})
})
onBeforeUnmount(() => {
	clearTimeout(detailFadeTimer)
	cancelAnimationFrame(detailFadeFrame)
	clearTimeout(regionTimer)
})
// The first time the map has a size: centre on my chip.
watch(
	() => mainCam.tile.value,
	(value) => value && me.value && !mainCam.isPlaced() && mainCam.place(me.value.x, me.value.y)
)

// --- Regions (#2432): the page has the areas and chips of the regions around its view (`loaded`),
// and gets moves only from there. When the view leaves them (pan, zoom, a jump, my chip walking
// on), it asks for the new ones, a moment after the view has settled.
const loadedRegions = ref(null)
let regionSize = 20
const REGION_SETTLE_MS = 250
const mainTiles = computed(() =>
	visibleTiles({
		pan: mainCam.pan,
		origin: mainCam.origin.value,
		tile: mainCam.tile.value,
		width: view.width,
		height: view.height,
	})
)
let regionTimer = null
let regionRequest = 0
watch(mainTiles, (tiles) => {
	clearTimeout(regionTimer)
	if (!me.value || !tiles || covered(loadedRegions.value, tiles, regionSize, gridSize().cols, gridSize().rows)) return
	regionTimer = setTimeout(() => loadRegions(), REGION_SETTLE_MS)
})

async function loadRegions() {
	const tiles = mainTiles.value
	if (!tiles) return refreshAll()
	const request = ++regionRequest
	let data
	try {
		data = await call(`${API}.get_regions`, { view: tiles })
	} catch {
		// The next change of view, heartbeat or event tries again.
		return
	}
	// A newer view asked meanwhile: its answer counts.
	if (request !== regionRequest || !data) return
	applyRegions(data)
}

// A user picked in the search whose region is still loading (#2432), for GLOW_WAIT_MS.
let glowWhenLoaded = null
const GLOW_WAIT_MS = 5000
function applyRegions(data) {
	loadedRegions.value = data.regions || null
	// Areas are added, not swapped: the one I meet in, or one being edited, must not drop out.
	// Deleted ones go with the next ophice_areas, which brings the whole list.
	if (data.areas?.length) {
		const fresh = new Map(data.areas.map((a) => [a.name, a]))
		setAreas([...areas.value.map((a) => fresh.get(a.name) || a), ...data.areas.filter((a) => !areas.value.some((b) => b.name === a.name))])
	}
	for (const chip of data.others || []) upsertOther(chip)
	// Someone picked in the search far away (#2432): their chip glows once it is here.
	if (glowWhenLoaded && chipOnMap(glowWhenLoaded)) {
		glow(glowWhenLoaded)
		glowWhenLoaded = null
	}
	// Chips that are no longer in the loaded regions: their moves stop coming, so they go.
	others.value = others.value.filter((o) => o.dummy || inLoaded(loadedRegions.value, o.x, o.y, regionSize))
	checkEncounters()
}
const adjustingBackground = ref(false)
// The map tools (spaces, background) are for map editors (#2071); the server checks it too.
const canEditMap = ref(false)
// Nothing here is sent to the others or changes my real position.
const debugOptions = [
	{ label: __("Simulate beam-in"), icon: "log-in", onClick: () => me.value && playBeam(me.value.user) },
	{
		// Shows on the mini map, so open a cockpit first (#2074).
		label: __("Simulate a ping"),
		icon: "bell",
		onClick: () => {
			const other = others.value.find((o) => !o.guest) || { user: "nobody@example.com", full_name: __("A colleague") }
			pingWalkUp(other)
			if (!props.cockpitOpen) toast({ title: __("Open a cockpit to see the ping on the mini map."), icon: "info" })
		},
	},
]
let layoutTimer = null

// Live for me while dragging; saved (and sent to everyone) a moment after the last change.
function setLayout(change) {
	const current = backgroundLayout.value
	if (change.fit) backgroundLayout.value = { ...FITTED, zoom: current.zoom || 1 }
	else if (change.fit === false) {
		// From "fit" to placed: start where the image lies now (covering the grid).
		const from = current.fit && imageBox.value ? imageBox.value : current
		backgroundLayout.value = { left: from.left, top: from.top, width: from.width, zoom: current.zoom || 1, ...change, fit: false }
	} else backgroundLayout.value = { ...current, ...change }
	clearTimeout(layoutTimer)
	layoutTimer = setTimeout(async () => {
		const { fit, left, top, width, zoom } = backgroundLayout.value
		try {
			await call(`${API}.set_background_layout`, { fit: fit ? 1 : 0, left, top, width, zoom })
		} catch (e) {
			notify.error(errorText(e) || __("The background could not be adjusted."))
		} finally {
			layoutTimer = null
		}
	}, 300)
}
const backgroundInput = ref(null)
const backgroundBusy = ref(false)

async function uploadBackground(event) {
	const file = event.target.files?.[0]
	event.target.value = ""
	if (!file) return
	backgroundBusy.value = true
	try {
		const form = new FormData()
		form.append("file", file, file.name)
		const response = await fetch(`/api/method/${API}.upload_background`, {
			method: "POST",
			body: form,
			headers: { "X-Frappe-CSRF-Token": window.csrf_token || "" },
		})
		const data = await response.json().catch(() => ({}))
		if (!response.ok) throw { messages: serverMessages(data) }
		background.value = data.message?.url || ""
	} catch (e) {
		notify.error(errorText(e) || __("The image could not be uploaded."))
	} finally {
		backgroundBusy.value = false
	}
}

async function removeBackground() {
	backgroundBusy.value = true
	try {
		await call(`${API}.remove_background`)
		background.value = ""
	} catch (e) {
		notify.error(errorText(e) || __("The background could not be removed."))
	} finally {
		backgroundBusy.value = false
	}
}

function serverMessages(data) {
	try {
		return JSON.parse(data._server_messages || "[]").map((m) => JSON.parse(m).message)
	} catch {
		return []
	}
}
// Every chip with its perimeter; "contact" when it touches another one (anyone's, so groups
// show as touching circles too).
const perimeterList = computed(() => {
	if (!me.value) return []
	const chips = [{ ...me.value, mine: true }, ...shownOthers.value.map((o) => ({ ...o, mine: false }))]
	return chips.map((chip) => ({
		user: chip.user,
		x: chip.x,
		y: chip.y,
		mine: chip.mine,
		// No contact in a space with a call: no encounter starts there.
		contact:
			!inCallArea(chip) &&
			chips.some(
				(o) => o.user !== chip.user && !inCallArea(o) && Math.hypot(o.x - chip.x, o.y - chip.y) < ENCOUNTER_DISTANCE
			),
	}))
})

function perimeterStyle(chip) {
	const span = PERIMETER_RADIUS * 2
	const size = span * tile.value
	// Centred on the chip's tile centre.
	const offset = 0.5 - PERIMETER_RADIUS
	return {
		width: `${size}px`,
		height: `${size}px`,
		transform: atTile(chip.x + offset, chip.y + offset, span),
	}
}

// Notices on the map (#2066): a card 320 px wide, kept inside the map.
const NOTICE_W = 320
const NOTICE_H = 110

// --- Which pop-up on the map is in front (PM, 2026-11-22): the one clicked or opened last.
// Chat bubbles, chat notices and burn notices share one order (z 21–39, below menus and dialogs).

const frontOrder = ref([])
function raise(key) {
	frontOrder.value = [...frontOrder.value.filter((k) => k !== key), key].slice(-18)
}
function zOf(key) {
	const index = frontOrder.value.indexOf(key)
	return index < 0 ? 20 : 21 + index
}

// Chat notices (#2091): a small icon at the space; a click opens the notice above it.
const noticeOpen = reactive({})
function openNotice(name) {
	noticeOpen[name] = true
	raise(`batch:${name}`)
}
function toggleNotice(notice) {
	seenIcons.add(noticeKey(notice))
	if (noticeOpen[notice.name]) shrinkNotice(notice.name)
	else openNotice(notice.name)
}
// An icon pulses until it was opened once per change (grace started, vote opened).
const seenIcons = reactive(new Set())
const noticeKey = (notice) => `${notice.name}:${notice.status}:${notice.vote_until || ""}`
function iconAtArea(notice) {
	const area = areas.value.find((a) => a.name === notice.area)
	if (!area) return { right: "8px", top: "8px", width: "22px", height: "22px", zIndex: 15 }
	const t = tile.value
	return {
		left: `${(area.x + area.width) * t - 11}px`,
		top: `${area.y * t - 11}px`,
		width: "22px",
		height: "22px",
		zIndex: 15,
	}
}
function shrinkNotice(name) {
	noticeOpen[name] = false
}

// Above its space; on it, at its top, when there is no room above (#2091).
function noticeAtArea(notice) {
	const area = areas.value.find((a) => a.name === notice.area)
	if (!area) return { right: "8px", top: "8px" }
	const t = tile.value
	const width = t * (me.value?.cols || 0)
	const left = (area.x + area.width / 2) * t - NOTICE_W / 2
	const above = area.y * t - NOTICE_H - 8
	return {
		left: `${Math.max(4, Math.min(width - NOTICE_W - 4, left))}px`,
		top: `${above >= 4 ? above : area.y * t + 6}px`,
	}
}
// The flames next to my chip: on its other side where the opened card (BURN_W × BURN_H) would leave the map.
const BURN_W = 260
const BURN_H = 150
const noticeAtMe = computed(() => {
	if (!me.value) return {}
	const t = tile.value
	const { x, y, cols, rows } = me.value
	const toLeft = (x + 1.15) * t + BURN_W > cols * t
	const upwards = (y - 0.3) * t + BURN_H > rows * t
	return {
		alignItems: toLeft ? "flex-end" : "flex-start",
		...(toLeft ? { right: `${(cols - x + 0.15) * t}px` } : { left: `${(x + 1.15) * t}px` }),
		...(upwards ? { bottom: `${(rows - y - 1) * t}px` } : { top: `${(y - 0.3) * t}px` }),
	}
})

function chipStyle(chip) {
	return {
		width: `${tile.value}px`,
		height: `${tile.value}px`,
		transform: atTile(chip.x, chip.y),
	}
}

const held = new Set()
// Keys pressed since the last frame: they move once even if already released again.
const tapped = new Set()
let shift = false
let frame = null
let lastTime = 0
// Walk with the right button (#2311): the spot my chip walks to (only I see its ring), or null.
const walkTarget = ref(null)
let walkRun = false
// Where the right button went down, so a right drag is not read as a click.
let rightDown = null
// The last right click that walked ({ x, y, t }): a second one right after it runs (#2416).
let lastRight = null

/** Whether a walk by right click runs: Shift, or the second click of a double right-click (#2416). */
function runsByRightClick(event, gesture) {
	const click = { x: event.clientX, y: event.clientY, t: event.timeStamp }
	const double = isDoubleClick(lastRight, click)
	lastRight = click
	return gesture.run || double
}

/** Walk my chip to a spot (tiles); `run` like Shift on the keys. */
function walkTo(spot, run) {
	if (!me.value || lifting || jump || flying.value) return
	stopTravel(true)
	chatWith.value = null
	backFromStatus()
	held.clear()
	tapped.clear()
	heldCount.value = 0
	walkTarget.value = clampSpot(spot, me.value.cols, me.value.rows)
	walkRun = run
	// Walking on: the stop before opens nothing (#2171).
	pendingStop.cancel()
	if (!frame) {
		lastTime = performance.now()
		frame = requestAnimationFrame(tick)
	}
}

/** A key, Space, Go to or leaving the window takes over from a walk. */
function stopWalk() {
	walkTarget.value = null
}
let saveTimer = null
let saved = null


function onKeydown(event) {
	shift = event.shiftKey
	// Over a cockpit only walking and jumping (#2155). The keys reach this page as long as nobody
	// clicked into the cockpit: right after a cockpit space opened it, or with the pointer on the
	// mini map. So a cockpit space never locks me in; walking out of it brings the map back.
	if (props.cockpitOpen && !isWalkKey(event, DIRECTIONS)) return
	// Cmd/Ctrl+F: the search (#2448), instead of the browser's find while Ophice is in front.
	// In a meeting's tiles there is no search card: the browser's find stays.
	if (me.value && mapSearch.value && opensSearch(event)) {
		event.preventDefault()
		mapSearch.value.focus()
		return
	}
	// Adjust (#2089): arrow keys move the image (1 px, with Shift half a tile), not the chip.
	if (adjustingBackground.value && imageBox.value && ARROWS[event.key] && !isTyping(event.target)) {
		event.preventDefault()
		const step = event.shiftKey ? 0.5 : 1 / (tile.value || 1)
		const [dx, dy] = ARROWS[event.key]
		const box = imageBox.value
		setLayout({ fit: false, left: Math.round((box.left + dx * step) * 1000) / 1000, top: Math.round((box.top + dy * step) * 1000) / 1000, width: box.width })
		return
	}
	if (!me.value || event.metaKey || event.ctrlKey || event.altKey || isTyping(event.target)) return
	// Esc: stop placing a meeting point, then clear the selection (PM, 2026-11-22).
	// Esc: stop planting my flag, close its menu (#2130).
	if (event.key === "Escape" && (placingFlag.value || flagMenuOpen.value)) {
		event.preventDefault()
		placingFlag.value = false
		flagAim.value = null
		flagMenuOpen.value = false
		return
	}
	if (event.key === "Escape" && calendarPeople.value && !placingPin.value) {
		event.preventDefault()
		closeCalendars()
		return
	}
	if (event.key === "Escape" && (placingPin.value || (selectedUsers.value.length && !chatWith.value))) {
		event.preventDefault()
		if (placingPin.value) placingPin.value = null
		else clearSelection()
		return
	}
	if (event.key === "Escape" && meetingArea.value && !Object.keys(bubbles).length && !document.fullscreenElement) {
		event.preventDefault()
		if (!meetingPanel.value?.exitFill()) leaveMeeting(true)
		return
	}
	// Esc closes the channel's chat until I walk out (also from the map, when it is open
	// without the cursor in it).
	if (event.key === "Escape" && channelOpen.value && !meetingArea.value && !event.repeat) {
		event.preventDefault()
		// A thread open: Esc goes back to the channel first (PM, 2026-12-20).
		if (channelChats.thread.value) channelChats.closeThread()
		else closeChannelChat()
		return
	}
	if (!held.size && !event.repeat) {
		// Started typing in the pause after a stop (#2171): that is a stop, open now.
		if (event.key.length === 1 && event.code !== "Space" && !DIRECTIONS[event.key.toLowerCase()]) pendingStop.flush()
		// Typed while the chat that just opened is still loading: keep it for the chat.
		if (bufferWhileOpening(event)) return
		// Esc said "walk on"; Enter brings the chat back while still next to the person.
		if (event.key === "Enter" && reopenDismissed()) {
			event.preventDefault()
			return
		}
	}
	// Space: jump, over other chips, so nobody gets stuck anywhere (PM, 2026-11-22). Again in
	// the air: double jump. Held until landing: hover with wings until it is let go.
	if (event.code === "Space") {
		event.preventDefault()
		spaceHeld = true
		if (event.repeat) return
		stopTravel(true)
		stopWalk()
		backFromStatus()
		if (!jump && !flying.value) startJump()
		else if (jump && !jump.doubled) doubleJump()
		return
	}
	const key = event.key.toLowerCase()
	if (!DIRECTIONS[key]) return
	event.preventDefault()
	// A key takes over from Go to and from a walk: the chip comes down where it is.
	stopTravel(true)
	stopWalk()
	backFromStatus()
	held.add(key)
	// Walking on: the stop before opens nothing (#2171).
	pendingStop.cancel()
	heldCount.value = held.size
	if (!event.repeat) tapped.add(key)
	if (!frame) {
		lastTime = performance.now()
		frame = requestAnimationFrame(tick)
	}
}

function onKeyup(event) {
	shift = event.shiftKey
	if (event.code === "Space") {
		spaceHeld = false
		if (flying.value) land()
		return
	}
	// With Shift held, "w" arrives as "W": lower-case both ways.
	const wasWalking = held.size > 0
	held.delete(event.key.toLowerCase())
	heldCount.value = held.size
	// Every key let go next to someone: the chat opens and has the keyboard (PM, 2026-11-21).
	// Whoever keeps a key held walks on, also when changing keys with overlap.
	if (wasWalking && !held.size && !flying.value && !jump) {
		restOffOthers()
		chatOnStop()
	}
}

/** The nearest chip within the encounter distance, or null. */
function nearestInRange() {
	// A space with a call has its own call and chat: no encounters in it, from either side.
	if (inCallArea(me.value)) return null
	let best = null
	for (const other of others.value) {
		// Guests (#2082) talk in the guest area's chat and meeting, not in encounters.
		if (other.offline || other.guest || inCallArea(other)) continue
		const distance = distanceTo(other)
		if (distance < ENCOUNTER_DISTANCE && (!best || distance < best.distance)) best = { other, distance }
	}
	return best?.other || null
}

/** The chat bubble with this person, unless it only shows why it could not be opened. */
function liveBubble(user) {
	const bubble = bubbles[user]
	return bubble && (bubble.loading || bubble.encounter) ? bubble : null
}

// Passing by (#2171): a stop next to someone opens the chat and call only after the site's
// encounter delay (#2303, Cockpit Settings → Ophice); walking on, jumping or Go to within it opens
// nothing. Meeting and cockpit spaces open at once (PM, 2026-12-04).
let encounterDelay = DEFAULT_ENCOUNTER_DELAY
const standing = () => !held.size && !flying.value && !jump && !travel && !walkTarget.value
const pendingStop = stopTimer(openEncounterOnStop, standing, () => encounterDelay)
function chatOnStop() {
	// Same check as the encounter's pause, without the pause (AI review of !1458).
	if (standing()) openSpaceOnStop()
	pendingStop.stopped()
}

/** Stood still after a stop inside a space: its meeting joins, a cockpit space opens its cockpit. */
function openSpaceOnStop() {
	joinAreaIfInside()
	// Walked from the mini map over a cockpit (#2155): nothing opens behind the cockpit.
	if (props.cockpitOpen) return
	openCockpitSpace()
}

/** Stood still next to someone: the chat opens (or gets the keyboard if already open). */
function openEncounterOnStop() {
	// Walked from the mini map over a cockpit (#2155): no chat opens behind the cockpit; the
	// other person can still start one, which the mini map pings.
	if (props.cockpitOpen) return
	const other = nearestInRange()
	if (!other || dismissed.has(other.user)) return
	const bubble = liveBubble(other.user)
	// No chat yet, or the last try failed (#2161): try again.
	if (!bubble) openBubble(other, { focus: true })
	else if (!bubble.loading) focusBubble(other.user)
	else bubble.focusOnOpen = true
}

function bufferWhileOpening(event) {
	const bubble = Object.values(bubbles).find((b) => b.loading && b.focusOnOpen)
	if (!bubble || event.key.length !== 1) return false
	event.preventDefault()
	bubble.pendingText += event.key
	return true
}

function reopenDismissed() {
	const other = nearestInRange()
	if (!other || !dismissed.has(other.user)) return false
	dismissed.delete(other.user)
	openBubble(other, { focus: true })
	return true
}

// Leaving the window drops every held key, or the chip would keep sailing.
function releaseAll() {
	// A flight comes down where it is, like on a key (AI review of !1303).
	stopTravel(true)
	stopWalk()
	held.clear()
	heldCount.value = 0
	tapped.clear()
	shift = false
	spaceHeld = false
	if (flying.value) land()
}

// --- Other chips: dummies from the site config and the people who have the page open (#2055).

let presenceTtlMs = 45000
const lastSeen = new Map()
const movingTimers = new Map()

// --- Beam-in (#2072): a column of light, the chip drops in. user -> start time while it plays.

const BEAM_MS = 1600
const beams = reactive({})

function playBeam(user) {
	const started = Date.now()
	beams[user] = started
	setTimeout(() => {
		if (beams[user] === started) delete beams[user]
	}, BEAM_MS)
}

// --- Lifted out of a meeting space (Leave, Esc): picked up, carried over the border, set down
// just outside. user -> start time while it plays; the others see it from the move's lift flag.

const LIFT_MS = 900
// The server's move limit counts per 5 seconds (MOVE_WINDOW in phamos/api/ophice.py).
const LIFT_RETRY_MS = 5000
const lifts = reactive({})
let lifting = false

function playLift(user) {
	const started = Date.now()
	lifts[user] = started
	setTimeout(() => {
		if (lifts[user] === started) delete lifts[user]
	}, LIFT_MS)
}

/** Set my chip down just outside the meeting space I left; it stays put when there is no room. */
function dropOut(area) {
	if (!me.value || areaAt(me.value)?.name !== area.name) return
	// Left in the middle of a jump or while hovering: back on the ground first, so other chips
	// count as obstacles again (blocked() ignores them in the air) and the jump doesn't go on.
	jump = null
	jumping.value = false
	doubleJumped.value = false
	flying.value = false
	spaceHeld = false
	const spot = dropSpotOutside(area, me.value, {
		cols: me.value.cols,
		rows: me.value.rows,
		isFree: (x, y) => !blocked(x, y),
		otherAreas: areas.value.filter((a) => a.name !== area.name && MEETING_KINDS.includes(a.kind || "Meeting")),
	})
	if (!spot) return
	// Keys held while it is carried do nothing: the chip is in a hand, not walking.
	stopWalk()
	held.clear()
	tapped.clear()
	lifting = true
	// The mini map grows back to the full map first; the carry starts once the chip stands at
	// its old spot on the full map, or it would fly in from where the mini map had it.
	nextTick(() =>
		requestAnimationFrame(() =>
			requestAnimationFrame(() => {
				setTimeout(() => (lifting = false), LIFT_MS)
				if (!me.value) return
				playLift(me.value.user)
				moveTo(spot.x, spot.y)
				clearTimeout(sendTimer)
				sendTimer = null
				lastSent = performance.now()
				sendLift(spot)
				scheduleSave()
				checkEncounters()
				leaveMeetingIfOutside()
			})
		)
	)
}

/**
 * Tell the others about the lift. Walking stays well under the server's move limit, but a lost
 * request would leave me standing in the meeting for them: one more try after the limit's window.
 */
function sendLift(spot, retry = true) {
	// Walked on meanwhile: the normal moves have told them already, an old spot would pull me back.
	const stillThere = () => me.value && round(me.value.x) === round(spot.x) && round(me.value.y) === round(spot.y)
	const again = () => retry && setTimeout(() => stillThere() && sendLift(spot, false), LIFT_RETRY_MS)
	call(`${API}.move`, { x: round(spot.x), y: round(spot.y), lift: 1 })
		.then((sent) => sent || again())
		.catch(again)
}

function upsertOther(chip) {
	if (!chip?.user || chip.user === me.value?.user) return
	// Outside my regions (#2432; an away chip of a closed page still goes to everyone): not drawn,
	// since its moves would not come.
	if (!chip.dummy && !inLoaded(loadedRegions.value, chip.x, chip.y, regionSize)) return
	if (chip.beam) playBeam(chip.user)
	lastSeen.set(chip.user, Date.now())
	const existing = others.value.find((o) => o.user === chip.user)
	// Away with the page closed (#2053): stays, greyed out; any heartbeat makes it live again.
	const values = { ...chip, offline: Boolean(chip.offline), status: chip.status || null }
	if (existing) Object.assign(existing, values)
	else others.value.push({ ...values, moving: false })
	checkEncounters()
}

const awayOver = (o) => !o.status?.until || Date.parse(o.status.until) + AWAY_GRACE_MS < Date.now()

function onRemoteMove(message) {
	const other = others.value.find((o) => o.user === message?.user)
	// A move from someone not on my grid yet (missed their join): ask for the full picture.
	if (!other) return message?.user && message.user !== me.value?.user && !message.gone ? refreshOthers() : null
	// Walked out of my regions (#2432), or into an area closed to me (#2442, `gone`): their next
	// moves won't come, so the chip goes now.
	if (message.gone || !inLoaded(loadedRegions.value, message.x, message.y, regionSize)) {
		others.value = others.value.filter((o) => o !== other)
		lastSeen.delete(other.user)
		return checkEncounters()
	}
	lastSeen.set(other.user, Date.now())
	// Only a lift that changes the place: a resent lift (its first answer got lost) plays once.
	if (message.lift && (other.x !== message.x || other.y !== message.y)) playLift(other.user)
	if (message.beam) playBeam(other.user)
	other.x = message.x
	other.y = message.y
	other.moving = true
	checkEncounters()
	noticeWalkUp(other)
	clearTimeout(movingTimers.get(other.user))
	movingTimers.set(
		other.user,
		setTimeout(() => (other.moving = false), REMOTE_MOVING_MS)
	)
}

function onRemoteLeave(message) {
	others.value = others.value.filter((o) => o.dummy || o.user !== message?.user)
	lastSeen.delete(message?.user)
	checkEncounters()
}

// Chips whose heartbeat stopped (tab killed, network gone) fade out after the presence TTL.
function pruneOthers() {
	const now = Date.now()
	others.value = others.value.filter((o) => {
		if (o.dummy || now - (lastSeen.get(o.user) || 0) < presenceTtlMs) return true
		// No heartbeat, but away: keep showing them, greyed out, until well after their return time.
		if (o.status?.kind === "away" && !awayOver(o)) return (o.offline = true)
		return false
	})
	checkEncounters()
}

// The chips of my regions again (#2432: only those), e.g. after a reconnect.
function refreshOthers() {
	return loadRegions()
}

// Before the map has a view: get_space, which also gives the regions around my chip.
async function refreshAll() {
	try {
		const data = await call(`${API}.get_space`)
		if (data.regions) loadedRegions.value = data.regions
		for (const chip of data.others || []) upsertOther(chip)
	} catch {
		// The next heartbeat or event tries again.
	}
}

// --- Encounters (#2056): one bubble per chip I am standing next to.

const bubbles = reactive({})
const bubbleRefs = {}
// Chats closed with Esc stay closed until the two walk apart (or Enter opens them again).
const dismissed = new Set()
// The open encounter with each chip, also while its bubble is closed (Esc): parting needs it.
const encounterByUser = new Map()
const bubbleList = computed(() => Object.values(bubbles))

// Video (#2059): one call at a time, with the nearest person whose chat is open.
const videoUser = computed(() => {
	// One call at a time: an area's meeting wins over the encounter call (#2060).
	if (!me.value || meetingArea.value) return null
	let best = null
	for (const bubble of Object.values(bubbles)) {
		if (!bubble.video) continue
		const other = others.value.find((o) => o.user === bubble.user)
		if (!other) continue
		const distance = Math.hypot(other.x - me.value.x, other.y - me.value.y)
		if (!best || distance < best.distance) best = { user: bubble.user, distance }
	}
	return best?.user || null
})

// The encounter call in its own Jitsi window (#2108): bigger, and without the 5-minute cap of
// embedded meet.jit.si calls. The bubble then leaves its embedded call (no double join). The
// window stays open when the two walk apart: the call is the person's own from then on.
const callWindows = {}
function openEncounterCall(bubble) {
	// Approached (#2165): in its own window, too, mic and camera off until I turn them on.
	const url = jitsiCallUrl(bubble.video, me.value?.full_name || "", { startOff: !!bubble.callOff })
	if (!url) return
	const name = encounterCallWindowName(bubble.video)
	const open = callWindows[name]
	if (open && !open.closed) {
		open.focus()
		return
	}
	const win = window.open(url, name, "popup,width=1200,height=800")
	if (!win) {
		toast({ title: __("The browser blocked the new window. Please allow pop-ups for this site."), icon: "alert-circle" })
		return
	}
	// The call page must not steer Ophice's tab (reverse tabnabbing).
	try {
		win.opener = null
	} catch {
		// some browsers do not allow it
	}
	callWindows[name] = win
	bubble.inWindow = true
}

// The bubble with the embedded call (#2108): on the stage, where and how big this user last left
// it. Kept per browser and user, like the meeting window's place; the place as share of the free
// room, so it stays inside the stage at every window size. Default: centred at the top. The size
// rules (video between 16:9 and 1:1, chat at least 144px, a dragged chat width narrows the video
// to 1:1 at most, #2135) are in callBox / resizeCall / splitCall.
const CALL_POS_KEY = "phamos_ophice_call_pos"
const callPos = ref({ x: 0.5, y: 0, w: CALL_DEFAULT.w, h: CALL_DEFAULT.h })
const callDrag = ref(null)
function isCallBubble(bubble) {
	return bubble.user === videoUser.value && !!bubble.video && !bubble.inWindow
}
function callPosKey() {
	return `${CALL_POS_KEY}:${me.value?.user || ""}`
}
watch(
	() => me.value?.user,
	(user) => {
		if (!user) return
		try {
			const pos = JSON.parse(localStorage.getItem(callPosKey()) || "null")
			if (pos && [pos.x, pos.y].every((v) => Number.isFinite(v) && v >= 0 && v <= 1)) {
				callPos.value = {
					x: pos.x,
					y: pos.y,
					w: Number.isFinite(pos.w) ? pos.w : CALL_DEFAULT.w,
					h: Number.isFinite(pos.h) ? pos.h : CALL_DEFAULT.h,
					...(Number.isFinite(pos.chat) ? { chat: pos.chat } : {}),
				}
			}
		} catch {
			// private window: the default place
		}
	},
	{ immediate: true }
)
// Place and size as shown: px on the stage.
const callLayout = computed(() => {
	const box = callBox(callPos.value, view)
	const freeW = Math.max(0, view.width - box.w)
	const freeH = Math.max(0, view.height - box.h)
	return { ...box, left: callPos.value.x * freeW, top: callPos.value.y * freeH }
})
function callBubbleStyle() {
	const box = callLayout.value
	return { left: `${box.left}px`, top: `${box.top}px`, width: `${box.w}px`, height: `${box.h}px` }
}
function setCallBox({ left, top, w, h }) {
	const freeW = Math.max(0, view.width - w)
	const freeH = Math.max(0, view.height - h)
	left = Math.max(0, Math.min(freeW, left))
	top = Math.max(0, Math.min(freeH, top))
	callPos.value = { ...callPos.value, x: freeW ? left / freeW : 0.5, y: freeH ? top / freeH : 0, w, h }
}
function setCallChat(chatW, dx) {
	callPos.value = { ...callPos.value, chat: splitCall(callPos.value, chatW, dx, view) }
}
// Arrow keys on the line between chat and video (#2135).
function splitCallBy(dx) {
	setCallChat(callLayout.value.chatW, dx)
	saveCallPos()
}
// Moved by a press anywhere on it, resized by its edges and corners; the call's frame ignores the
// pointer meanwhile (else Jitsi takes the moves).
function startCallDrag(event, kind = "move") {
	if (event.button !== 0) return
	event.preventDefault()
	const { left, top, w, h, chatW } = callLayout.value
	callDrag.value = { kind, x: event.clientX, y: event.clientY, from: { left, top, w, h, chatW } }
	window.addEventListener("pointermove", moveCall)
	window.addEventListener("pointerup", stopCallDrag)
	window.addEventListener("pointercancel", stopCallDrag)
}
function moveCall(event) {
	const drag = callDrag.value
	if (!drag) return
	const dx = event.clientX - drag.x
	const dy = event.clientY - drag.y
	if (drag.kind === "move") setCallBox({ ...drag.from, left: drag.from.left + dx, top: drag.from.top + dy })
	else if (drag.kind === "split") setCallChat(drag.from.chatW, dx)
	else setCallBox(resizeCall(drag.from, drag.kind, dx, dy, view))
}
function stopCallDrag() {
	callDrag.value = null
	window.removeEventListener("pointermove", moveCall)
	window.removeEventListener("pointerup", stopCallDrag)
	window.removeEventListener("pointercancel", stopCallDrag)
	saveCallPos()
}
function saveCallPos() {
	try {
		localStorage.setItem(callPosKey(), JSON.stringify(callPos.value))
	} catch {
		// private window: the place lasts until the reload
	}
}
// Ophice closed in the middle of a drag: no listeners left behind.
onBeforeUnmount(() => {
	if (callDrag.value) stopCallDrag()
})

function setBubbleRef(user, el) {
	if (el) bubbleRefs[user] = el
	else delete bubbleRefs[user]
}

// A 1:1 chat being resized (#2414): its top left stays where it was, so the corner follows the
// pointer; afterwards it is placed between the chips again.
const pinnedBubble = ref(null)

function bubbleStyle(bubble) {
	const other = others.value.find((o) => o.user === bubble.user)
	if (!other || !me.value) return { display: "none" }
	const pin = pinnedBubble.value
	if (pin?.user === bubble.user) return { left: `${pin.left}px`, top: `${pin.top}px`, transform: "none" }
	const t = tile.value
	const gridWidth = t * me.value.cols
	const centreX = ((me.value.x + other.x) / 2 + 0.5) * t
	// Only the chat sits here; with the call the bubble is on the stage (callBubbleStyle, #2108).
	// Resized (#2414): its own size, the same for every 1:1 chat.
	const width = bubbleSize.value?.width ?? BUBBLE_WIDTH
	const left = Math.max(width / 2 + 4, Math.min(gridWidth - width / 2 - 4, centreX))
	const top = Math.min(me.value.y, other.y)
	// Near the top edge the bubble hangs below the chips instead (their legs need ~0.5 tile).
	if (top * t < (bubbleSize.value?.height ?? 270)) {
		return { left: `${left}px`, top: `${(Math.max(me.value.y, other.y) + 1.6) * t}px`, transform: "translateX(-50%)" }
	}
	return { left: `${left}px`, top: `${(top - 0.1) * t}px`, transform: "translate(-50%, -100%)" }
}

function distanceTo(other) {
	return Math.hypot(other.x - me.value.x, other.y - me.value.y)
}

function checkEncounters() {
	if (!me.value) return
	for (const other of others.value) {
		const distance = distanceTo(other)
		// Guests have no chat bubble: standing next to one is meeting them, until this page closes.
		if (other.guest && distance < ENCOUNTER_DISTANCE) fog.meet(other.user)
		// Chats don't open by walking past: they open when the keys are let go (chatOnStop) or
		// when the other person starts one (onEncounterStarted).
		if (distance > PART_DISTANCE) {
			delete bubbles[other.user]
			dismissed.delete(other.user)
			partFrom(other.user)
		}
	}
	// Someone who left the page also leaves the chat.
	for (const user of new Set([...Object.keys(bubbles), ...encounterByUser.keys()])) {
		if (!others.value.some((o) => o.user === user && !o.offline)) {
			delete bubbles[user]
			partFrom(user)
		}
	}
}

async function openBubble(other, { focus = false, fromPeer = false, answer = false } = {}) {
	const opening = encounterOpening({ fromPeer, answer })
	const bubble = reactive({
		pendingText: "",
		focusOnOpen: focus,
		user: other.user,
		peer: { user: other.user, full_name: other.full_name, user_image: other.user_image },
		encounter: null,
		messages: [],
		loading: true,
		error: "",
		sending: false,
		// The other person walked up (#2165): my call joins at once. Muted until the server says
		// otherwise (#2292); the call only starts once `video` is set below.
		callOff: opening.callOff,
		// The colour of the space where we met (#2414), or null outside every space.
		hue: spaceHueAt(me.value),
	})
	bubbles[other.user] = bubble
	try {
		// Starting a chat myself means I'm back (#2168).
		if (opening.backToAvailable) await backFromStatus()
		// The server checks that we really stand together: my latest spot goes first.
		await call(`${API}.move`, { x: round(me.value.x), y: round(me.value.y) })
		const data = await call(`${API}.open_encounter`, { with_user: other.user })
		bubble.encounter = data.encounter
		bubble.messages = data.messages || []
		// Approached: mic and camera on right away, unless the server says I join muted (#2292).
		bubble.callOff = encounterOpening({ fromPeer, answer, approachedMuted: !!data.approached_muted }).callOff
		bubble.video = data.video || null
		encounterByUser.set(other.user, data.encounter)
		// We have met (#2485): the fog hides them from me no longer (open_encounter keeps it).
		fog.meet(other.user)
		// Met again before the chat burned: it goes on.
		delete notices[data.encounter]
	} catch (e) {
		bubble.error = errorText(e) || __("The chat could not be opened.")
	} finally {
		bubble.loading = false
	}
	if (!bubble.encounter || bubbles[other.user] !== bubble) return
	// Started here with a key: the chat has the keyboard. Started by the other person: only
	// if I'm standing; whoever is walking walks on.
	if (bubble.focusOnOpen || (fromPeer && !held.size)) focusBubble(other.user, bubble.pendingText)
	bubble.pendingText = ""
}

async function focusBubble(user, text = "") {
	await nextTick()
	if (!bubbles[user]?.encounter) return
	bubbleRefs[user]?.focus()
	if (text) bubbleRefs[user]?.insert(text)
}

// --- Encounter alert (#2135): someone started a chat with me. Chime, tab title while the tab is
// hidden, browser notification while I look elsewhere. Only for me, not for the one who started it.

const encounterAlert = createEncounterAlert({
	win: window,
	doc: document,
	storage: (() => {
		try {
			return window.localStorage
		} catch {
			return null
		}
	})(),
	Notify: typeof Notification === "undefined" ? null : Notification,
	Audio: window.AudioContext || window.webkitAudioContext || null,
})
const alertMuted = ref(encounterAlert.isMuted())
const alertPermission = ref(encounterAlert.permission())
const bell = computed(() => bellState(alertMuted.value, alertPermission.value))
const bellTitle = computed(
	() =>
		({
			ask: __("Get a sound and a browser notification when someone starts a chat with you"),
			on: __("Sound and notification on when someone starts a chat with you. Click to mute."),
			blocked: __("Sound on when someone starts a chat with you. Browser notifications are blocked in this browser. Click to mute."),
			muted: __("Muted: no sound or notification when someone starts a chat with you. Click to turn on."),
		})[bell.value]
)

async function clickBell() {
	encounterAlert.unlock()
	if (bell.value === "ask") {
		alertPermission.value = await encounterAlert.requestPermission()
	} else {
		encounterAlert.setMuted(!alertMuted.value)
		alertMuted.value = encounterAlert.isMuted()
	}
}

function alertEncounter(other) {
	alertPermission.value = encounterAlert.permission()
	encounterAlert.notify(__("{0} wants to chat", [other.full_name]), { icon: other.user_image || OPHICE_ICON })
}

// Browsers play sound only after a key press or click on the page. On every one, not just the
// first: some browsers (Safari) suspend the sound again while the tab is in the background.
const unlockAudio = () => encounterAlert.unlock()

// The other person started the chat (open_encounter tells this page): open it here too.
function onEncounterStarted(message) {
	// Met (#2485), also when no chat opens here (in a cockpit): the server keeps it for both.
	fog.meet(message?.with)
	// Away (#2168): nothing opens, no call (the server refuses it too). Be right back opens, muted (#2292).
	if (me.value?.status?.kind === "away") return
	const other = others.value.find((o) => o.user === message?.with)
	// In a cockpit (#2074): the mini map pings; the chat opens when I go back to the map.
	if (other && props.cockpitOpen) {
		// Already chatting with them (the bubble stays open behind the cockpit), or Esc closed it: no alert.
		if (!bubbles[other.user] && !dismissed.has(other.user)) alertEncounter(other)
		pingWalkUp(other)
		return
	}
	// A bubble that failed to open (e.g. they were reloading) gives way to their chat (#2161).
	if (!other || liveBubble(other.user) || dismissed.has(other.user)) return
	if (distanceTo(other) > PART_DISTANCE || inCallArea(me.value) || inCallArea(other)) return
	alertEncounter(other)
	openBubble(other, { fromPeer: true })
}

// How many movement keys are held (for templates that care whether the user walks).
const heldCount = ref(0)
// Esc: the chat closes and the keys move the chip again.
function closeBubble(user) {
	if (pinnedBubble.value?.user === user) pinnedBubble.value = null
	delete bubbles[user]
	dismissed.add(user)
	document.activeElement?.blur?.()
}

async function sendMessage(bubble, text, done) {
	if (!bubble.encounter) return
	bubble.sending = true
	try {
		addMessage(bubble, await call(`${API}.send_encounter_message`, { encounter: bubble.encounter, text }))
		done()
	} catch (e) {
		bubble.error = errorText(e) || __("The message could not be sent.")
	} finally {
		bubble.sending = false
	}
}

function addMessage(bubble, message) {
	if (message && !bubble.messages.some((m) => m.name === message.name)) bubble.messages.push(message)
}

function onEncounterMessage(payload) {
	const bubble = Object.values(bubbles).find((b) => b.encounter && b.encounter === payload?.encounter)
	if (bubble) addMessage(bubble, payload.message)
	const message = payload?.message
	if (props.cockpitOpen && message && message.owner !== me.value?.user) {
		addPing("message", __("{0}: {1}", [nameOf(message.owner), (message.text || "").slice(0, 80)]), { user: message.owner })
	}
}

// frappe-ui's call() puts the server's frappe.throw texts into error.messages.
function errorText(e) {
	const first = Array.isArray(e?.messages) ? e.messages[0] : ""
	if (!first || typeof first !== "string") return ""
	return new DOMParser().parseFromString(first, "text/html").body.textContent || ""
}

// --- Meeting areas (#2060).

const areas = ref([])
// The areas I may not enter (#2442): the server sends them as outline and name only.
const walls = computed(() => areas.value.filter((a) => a.closed))
const editingAreas = ref(false)
const areaDraft = ref(null)
// Spaces (#2436): land with owners that areas lie in; map editors draw them in edit mode.
const spaces = ref([])
// Who may enter (#2442): Map Editors and the owners of the area's space change it. A stored area
// says so itself; a new one goes by the space its middle lies in.
const canSetAccess = computed(() => {
	const draft = areaDraft.value
	if (!draft) return false
	if (draft.name) return Boolean(draft.can_set_access)
	if (canEditMap.value) return true
	const cx = draft.x + draft.width / 2
	const cy = draft.y + draft.height / 2
	const space = spaces.value.find((sp) => cx >= sp.x && cx <= sp.x + sp.width && cy >= sp.y && cy <= sp.y + sp.height)
	return Boolean(space?.owners?.some((o) => o.user === me.value?.user))
})
const spaceSizes = ref({})
const spaceDraft = ref(null)
// My space I ask more room for (#2438), or null.
const roomSpace = ref(null)
// Planned and ended areas and spaces, to reuse (#2439).
const historyOpen = ref(false)
const editTarget = ref("areas")
// Building in my own space (#2437): where I may build, which spaces I may move, claiming mine.
const buildableSpaces = ref([])
const movableSpaces = ref([])
const canClaimSpace = ref(false)
const claimBusy = ref(false)
async function startClaim() {
	try {
		const spot = await call("phamos.api.ophice_spaces.suggest_personal_space")
		claimSpot.value = { ...spot, grows: spot.cols > me.value.cols || spot.rows > me.value.rows }
		// Show the spot: the camera goes there (the grid grows only on confirm).
		mainCam.place(spot.x + spot.width / 2, spot.y + spot.height / 2)
	} catch (e) {
		toast({ title: errorText(e) || __("No spot found for your space."), icon: "alert-circle" })
	}
}
async function confirmClaim() {
	claimBusy.value = true
	try {
		const spot = claimSpot.value
		await call("phamos.api.ophice_spaces.claim_space", { x: spot.x, y: spot.y })
		canClaimSpace.value = false
		// The map has its new size before the suggestion goes: the camera stays on my space.
		await reloadSpaces()
		claimSpot.value = null
		// Straight into building: edit mode, areas.
		editTarget.value = "areas"
		editingAreas.value = true
	} catch (e) {
		toast({ title: errorText(e) || __("Your space could not be claimed."), icon: "alert-circle" })
		// Someone took the spot in between: show the new suggestion.
		claimSpot.value = null
		startClaim()
	} finally {
		claimBusy.value = false
	}
}
async function moveSpace(space, to) {
	try {
		await call("phamos.api.ophice_spaces.move_space", { name: space.name, x: to.x, y: to.y })
		await reloadSpaces()
	} catch (e) {
		toast({ title: errorText(e) || __("The space could not be moved."), icon: "alert-circle" })
	}
}
watch(editingAreas, (on) => !on && (editTarget.value = "areas"))
/** After a change in the space dialog: also without realtime (the event brings the same). */
async function reloadSpaces() {
	try {
		const data = (await call("phamos.api.ophice_spaces.get_spaces", { mine: 1 })) || {}
		spaces.value = data.spaces || []
		buildableSpaces.value = data.buildable || []
		movableSpaces.value = data.movable || []
		refreshOffer()
		if (data.cols && me.value) Object.assign(me.value, { cols: data.cols, rows: data.rows })
	} catch {
		// The realtime event brings them.
	}
}
// The fitting timesheet where I stand (#2493), offered on the timer's menu.
const { offer: placeOffer, refresh: refreshOffer, remember: rememberProject } = usePlaceTimesheet({ me, areas, spaces })
/** A space drawn on the map; a click without dragging places one of the default size. */
function drawSpace(rect) {
	const type = "Team"
	const land = rect.width ? rect : placeDefault(rect, type, spaceSizes.value, me.value.cols, me.value.rows)
	spaceDraft.value = { ...land, space_type: type, fromClick: !rect.width }
}
const meetingArea = ref(null)
// A meeting starts or ends (#2089): the map changes size; centre it on my chip.
watch(
	() => meetingArea.value?.name,
	(name) => !name && (mapBig.value = false)
)
watch(
	() => meetingArea.value?.name,
	() =>
		nextTick(() => {
			if (!me.value) return
			if (meetingArea.value) miniCam.place(me.value.x, me.value.y)
			else mainCam.place(me.value.x, me.value.y)
		})
)
// Left with Esc or "Leave": no rejoining until walking out of that area.
let meetingLeftHere = null

/** The colour of the space (of any kind) this chip stands in, or null (#2414). */
function spaceHueAt(chip) {
	if (!chip) return null
	const space = areas.value.find((a) => contains(a, chip.x + 0.5, chip.y + 0.5))
	return space?.color_hue ?? null
}

function areaAt(chip) {
	if (!chip) return null
	const cx = chip.x + 0.5
	const cy = chip.y + 0.5
	// Meeting spaces only: the start space (#2072) has no meeting, chat or glow.
	return (
		areas.value.find(
			(a) =>
				!a.closed &&
				MEETING_KINDS.includes(a.kind || "Meeting") &&
				// A cockpit or meeting space only has a meeting when it has a link (#2076); a meeting
				// space may just hold a channel's chat.
				(!["Cockpit", "Meeting"].includes(a.kind || "Meeting") || a.has_call) &&
				contains(a, cx, cy)
		) || null
	)
}

/** Inside a meeting space with a call (Jitsi link): no encounters there, the space's call and chat collide with them. */
function inCallArea(chip) {
	return !!areaAt(chip)?.has_call
}

// Who stands in which area, from the chips on the map (#2067): the meeting groups and colours by it.
const areaOfUser = computed(() => {
	const map = {}
	for (const chip of [me.value, ...others.value]) {
		if (!chip || chip.offline) continue
		const area = areaAt(chip)
		if (area) map[chip.user] = area
	}
	return map
})

// The people standing in my meeting, from the map (live, unlike the people list): me first.
const huddle = computed(() => {
	const name = meetingArea.value?.name
	if (!name) return []
	return [me.value, ...others.value].filter((chip) => chip && areaOfUser.value[chip.user]?.name === name)
})

// --- Cockpit spaces (#2076): stop inside and its cockpit opens (once per visit to the space).

const autoCockpit = ref(true)
let cockpitSpaceHere = null

function cockpitSpaceAt(chip) {
	if (!chip) return null
	const cx = chip.x + 0.5
	const cy = chip.y + 0.5
	return areas.value.find((a) => a.kind === "Cockpit" && !a.closed && contains(a, cx, cy)) || null
}

function openCockpitSpace() {
	const space = cockpitSpaceAt(me.value)
	if (!space) {
		cockpitSpaceHere = null
		return
	}
	if (!autoCockpit.value || cockpitSpaceHere === space.name || props.cockpitOpen) return
	cockpitSpaceHere = space.name
	const cockpit = cockpits.value.find((c) => c.route === space.cockpit)
	if (cockpit) openCockpit(cockpit)
	else toast({ title: __("You can't open {0}; you can still use this space and its meeting.", [space.cockpit_title || space.cockpit]), icon: "info" })
}

/**
 * Open a cockpit (shortcut bar or cockpit space). The mini map stays in the page, docked in the
 * cockpit's sidebar (#2155); since the call is embedded (#2108) it needs no window of its own.
 * Its "Float" button still puts it on top of other windows.
 */
function openCockpit(cockpit) {
	foldNarrowMenus()
	emit("open-cockpit", cockpit)
}

async function setAutoCockpit(on) {
	autoCockpit.value = on
	try {
		await call(`${API}.set_auto_cockpit`, { on: on ? 1 : 0 })
	} catch {
		autoCockpit.value = !on
	}
}

function joinAreaIfInside() {
	const area = areaAt(me.value)
	if (!area || meetingArea.value?.name === area.name || meetingLeftHere === area.name) return
	meetingArea.value = area
	if (area.has_call) fetchCallRoom(area)
}

/** The room of the call I step into comes from the server, only for someone inside (#2445). A
 * refusal or a failure shows in the panel with "Try again"; a failure (network, server) is retried
 * twice by itself, a refusal never: it would only be refused again. */
let callRetry = null
async function fetchCallRoom(area, attempt = 0) {
	clearTimeout(callRetry)
	const stillHere = () => meetingArea.value?.name === area.name && meetingArea.value.call_id === area.call_id
	if (stillHere() && meetingArea.value.call_error) meetingArea.value = { ...meetingArea.value, call_error: "" }
	try {
		// The server checks where it sees me: my spot goes with the request.
		const room = await call(`${API}.join_call`, { area: area.name, x: round(me.value.x), y: round(me.value.y) })
		// Still in that area, and it was not changed meanwhile.
		if (!stillHere()) return
		meetingArea.value = { ...meetingArea.value, jitsi_domain: room.jitsi_domain, jitsi_room: room.jitsi_room, call_error: "" }
	} catch (e) {
		if (!stillHere()) return
		const { retryIn } = joinCallFailure(e, attempt)
		if (retryIn) {
			callRetry = setTimeout(() => stillHere() && fetchCallRoom(meetingArea.value, attempt + 1), retryIn)
			return
		}
		meetingArea.value = { ...meetingArea.value, call_error: errorText(e) || __("The call could not be joined.") }
	}
}

function retryCallRoom() {
	if (meetingArea.value?.has_call && !meetingArea.value.jitsi_room) fetchCallRoom(meetingArea.value)
}

function leaveMeetingIfOutside() {
	const here = areaAt(me.value)
	if (meetingLeftHere && here?.name !== meetingLeftHere) meetingLeftHere = null
	if (meetingArea.value && here?.name !== meetingArea.value.name) leaveMeeting(false)
}

function leaveMeeting(byChoice) {
	const left = meetingArea.value
	clearTimeout(callRetry)
	closeMeetingPip()
	// Leaving the space ends the call, also in its own window (PM, 2026-11-22).
	if (poppedOut.value) closeMeetingWindow()
	poppedOut.value = null
	if (byChoice && left) meetingLeftHere = left.name
	meetingArea.value = null
	// A "Not saved" chat burns once nobody is left in the area (#2062).
	if (left) call(`${API}.leave_area`, { area: left.name }).catch(() => {})
	// Left by choice while still standing inside: lifted out, so nobody sees me in the meeting.
	if (byChoice && left) dropOut(left)
}

// The space's colour around the meeting's people and chat (#2078), as around the meeting window.
const meetingFrameStyle = computed(() => {
	const h = meetingArea.value?.color_hue ?? 220
	return {
		border: `3px solid hsl(${h} 75% 50%)`,
		background: `hsl(${h} 75% 50% / 0.08)`,
		boxShadow: `0 0 18px 4px hsl(${h} 75% 50% / 0.4)`,
	}
})

// --- Guest chat (#2083) in guest and customer meeting areas: loaded when I step in, new messages
// arrive over realtime (the server tells everyone standing in the area).

const GUEST_API = "phamos.api.ophice_guest"
const guestChat = reactive({ area: "", messages: [] })

async function loadGuestChat(area) {
	guestChat.area = area.name
	guestChat.messages = []
	try {
		const data = await call(`${GUEST_API}.get_guest_chat`, { area: area.name })
		if (guestChat.area === area.name) guestChat.messages = data.messages || []
	} catch {
		// Not inside (yet): the next message or step brings it.
	}
}

function onGuestChat(payload) {
	if (payload?.area !== guestChat.area || !payload.message) return
	if (!guestChat.messages.some((m) => m.name === payload.message.name)) guestChat.messages.push(payload.message)
}

async function sendGuestChat(text) {
	const message = await call(`${GUEST_API}.send_guest_chat`, { area: meetingArea.value.name, text })
	onGuestChat({ area: guestChat.area, message })
}

watch(
	() => meetingArea.value?.name,
	() => {
		const area = meetingArea.value
		if (area && GUEST_KINDS.includes(area.kind)) loadGuestChat(area)
		else guestChat.area = ""
	}
)

// --- The meeting in its own browser window (#2078). meet.jit.si ends embedded calls after
// 5 minutes; opened directly it runs up to 95. Ophice then drops its own call (no double join).

const poppedOut = ref(null)
// Closed by hand (the x of that window): the person is out of the call until they open it again.
const meetingWindowClosed = ref(false)
let meetingWindow = null
let windowWatch = null

function popOut() {
	const area = meetingArea.value
	if (!area) return
	// Straight in, mic and camera on, my name filled in (#2108).
	const url = jitsiCallUrl({ domain: area.jitsi_domain, room: area.jitsi_room }, me.value?.full_name || "")
	if (!url) return
	if (meetingWindow && !meetingWindow.closed && poppedOut.value === area.name) {
		// Brings it to the front once; only picture-in-picture keeps a video in front.
		meetingWindow.focus()
		return
	}
	// Opened right over the meeting window, same size. After that it shows another site, and the
	// browser no longer lets Ophice move it.
	const at = meetingPanel.value?.screenRect?.()
	const place = at
		? `left=${at.left},top=${at.top},width=${Math.max(480, at.width)},height=${Math.max(360, at.height)}`
		: "width=1200,height=800"
	meetingWindow = window.open(url, `ophice-meeting-${area.name}`, `popup,${place}`)
	if (!meetingWindow) {
		toast({ title: __("The browser blocked the new window. Please allow pop-ups for this site."), icon: "alert-circle" })
		return
	}
	// The meeting page must not be able to steer Ophice's tab (reverse tabnabbing); Ophice keeps
	// its own handle to bring the window forward and close it.
	try {
		meetingWindow.opener = null
	} catch {
		// some browsers do not allow it; the window then keeps the link
	}
	poppedOut.value = area.name
	meetingWindowClosed.value = false
	clearInterval(windowWatch)
	windowWatch = setInterval(() => {
		if (meetingWindow?.closed) {
			meetingWindowClosed.value = true
			clearInterval(windowWatch)
		}
	}, 1000)
}

/** Close the meeting's own window, if Ophice opened it (lost after a reload of Ophice). */
function closeMeetingWindow() {
	clearInterval(windowWatch)
	try {
		meetingWindow?.close()
	} catch {
		// already gone
	}
	meetingWindow = null
	meetingWindowClosed.value = false
}

function bringBack() {
	closeMeetingWindow()
	poppedOut.value = null
}

// --- The meeting over an open cockpit (#2075): the same window and column, fixed to the browser
// window (bottom right by default, placement kept), or in a floating window on top of everything.

const viewport = reactive({ width: window.innerWidth, height: window.innerHeight })
function onViewportResize() {
	viewport.width = window.innerWidth
	viewport.height = window.innerHeight
}
window.addEventListener("resize", onViewportResize)
const FLOAT_RECT_KEY = "phamos_ophice_meeting_float_rect"
function defaultFloatRect() {
	const w = Math.min(460, viewport.width * 0.4)
	const h = Math.min(320, viewport.height * 0.45)
	return { x: (viewport.width - w - 16) / viewport.width, y: (viewport.height - h - 16) / viewport.height, w: w / viewport.width, h: h / viewport.height }
}
function storedFloatRect() {
	try {
		const rect = JSON.parse(localStorage.getItem(FLOAT_RECT_KEY) || "null")
		if (rect && ["x", "y", "w", "h"].every((k) => Number.isFinite(rect[k]) && rect[k] >= 0 && rect[k] <= 1)) return rect
	} catch {
		// private window
	}
	return null
}
const floatRectStored = ref(storedFloatRect())
const floatRect = computed(() => floatRectStored.value || defaultFloatRect())
function setFloatRect(rect) {
	floatRectStored.value = rect
	try {
		localStorage.setItem(FLOAT_RECT_KEY, JSON.stringify(rect))
	} catch {
		// private window: the placement lasts until the reload
	}
}
// People and chat to the left of the floating call, bottom-aligned with it.
const FLOAT_COLUMN_W = 320
const floatingColumnStyle = computed(() => {
	const r = floatRect.value
	const left = r.x * viewport.width
	const bottom = (r.y + r.h) * viewport.height
	const height = Math.min(440, viewport.height - 32)
	return {
		left: `${Math.max(8, left - FLOAT_COLUMN_W - 12)}px`,
		top: `${Math.max(8, bottom - height)}px`,
		width: `${FLOAT_COLUMN_W}px`,
		height: `${height}px`,
	}
})

// Where the call and chat sit inside the mini map (#2075): reported by the mini map.
const dockRects = ref(null)
function rectPx(rect) {
	return { left: `${rect.left}px`, top: `${rect.top}px`, width: `${rect.width}px`, height: `${rect.height}px` }
}
watch(
	() => props.cockpitOpen,
	(open) => {
		if (open) return
		dockRects.value = null
		// Back in the office (PM, 2026-11-22): the floating window closes and call and chat come
		// back onto the map. A meeting in its own browser window (the long one, #2078) stays there.
		if (pipBody.value) closeMeetingPip()
	}
)

// Over a cockpit, walking from the mini map out of the area I stood in when the cockpit opened
// takes me back to the map (PM, 2026-11-25, #2155). The keys stay held, so the chip walks on there.
// Opened outside any area: walking keeps the cockpit. Opened by a reload of /open/..., my chip
// and the areas arrive after the cockpit: the start area is taken once both are there.
let cockpitArea = null
watch(
	() => (props.cockpitOpen && me.value && areas.value.length ? areas.value : null),
	(loaded) => {
		cockpitArea = loaded ? areaUnder(loaded, me.value)?.name || null : null
	},
	{ immediate: true }
)
watch(
	() => me.value && [me.value.x, me.value.y],
	() => {
		if (!props.cockpitOpen || !walkedOut(cockpitArea, areas.value, me.value)) return
		cockpitArea = null
		emit("back-to-map")
	}
)

// --- The mini map (#2155) hands the keyboard back when the pointer leaves it.
/** The pointer left the mini map: the keyboard goes back to the cockpit page. */
function giveKeysToCockpit() {
	document.querySelector("iframe[data-ophice-frame]")?.focus()
}

const pipBody = ref(null)
/** From the mini map: the map, and in a meeting the call and chat with it, in one floating window. */
async function floatAll() {
	pipBody.value = await openFloatingWindow({
		width: meetingArea.value ? 420 : 320,
		height: meetingArea.value ? 760 : 440,
		onClose: () => (pipBody.value = null),
	})
}
async function floatMeeting() {
	// The call moves into the floating window: Jitsi joins again there (an iframe that moves restarts).
	pipBody.value = await openFloatingWindow({
		width: 480,
		height: 760,
		onClose: () => (pipBody.value = null),
	})
}
function closeMeetingPip() {
	pipBody.value?.ownerDocument?.defaultView?.close()
	pipBody.value = null
}

// Left column of the meeting view: the area chat fills it down to the mini map.
// The chat (with the people of the meeting) in its tile (#2091).
const areaChatStyle = computed(() => (tileRects.value?.chat ? rectStyle(tileRects.value.chat) : {}))

// --- People list (#2063) and "chat with" (list or map).

// The old sidebar's: only read, for the menus' first sizes (#2496).
const SIDEBAR_KEY = "phamos_ophice_sidebar_open"
const MENUS_KEY = "phamos_ophice_menus"
const PEOPLE_REFRESH_MS = 15000
const people = ref([])
const hideDetails = ref(false)
const chatWith = ref(null)
// Inviting a guest to a customer meeting (#2084): { guest, at }.
const guestInvite = ref(null)
// --- Text size (#2091): scales Ophice's text and controls (they are in rem) and the cockpit inside
// Ophice; not the map, which has its own zoom (#2089). Remembered in this browser.
const UI_SCALES = [0.85, 0.9, 1, 1.1, 1.25, 1.4, 1.6]
const UI_SCALE_KEY = "phamos_ophice_text_size"
const BASE_FONT_PX = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
function readUiScale() {
	try {
		const value = parseFloat(localStorage.getItem(UI_SCALE_KEY))
		return UI_SCALES.includes(value) ? value : 1
	} catch {
		return 1
	}
}
const uiScale = ref(readUiScale())
function setUiScale(value) {
	uiScale.value = value
	try {
		localStorage.setItem(UI_SCALE_KEY, String(value))
	} catch {
		// private window: back to normal after a reload
	}
}
function stepUiScale(by) {
	const index = UI_SCALES.indexOf(uiScale.value)
	setUiScale(UI_SCALES[Math.max(0, Math.min(UI_SCALES.length - 1, (index < 0 ? 2 : index) + by))])
}
watch(
	uiScale,
	(value) => {
		document.documentElement.style.fontSize = value === 1 ? "" : `${BASE_FONT_PX * value}px`
		// The cockpit in Ophice's frame follows (App.vue / CockpitFrame.vue listen).
		window.dispatchEvent(new CustomEvent("ophice-text-size", { detail: value }))
	},
	{ immediate: true }
)

// The search: its methods (focus) and its card's room at the top (#2449).
const mapSearch = ref(null)
// Dragged onto the map it covers no side of it any more.
watch(
	() => [mapSearch.value, mapSearch.value?.moved],
	([card, moved]) => cardInsets.track("search", moved ? "free" : "top")(card),
	{ flush: "post" }
)
let peopleTimer = null
let peopleSoon = null

function readFlag(key, fallback) {
	try {
		const value = localStorage.getItem(key)
		return value === null ? fallback : value === "1"
	} catch {
		return fallback
	}
}

// The menus at the right (#2496): each a single icon, a strip of icons, or open with names;
// remembered in this browser (their places too: useMovable). At first as the sidebar was.
const MENU_NAMES = ["timer", "today", "cockpits", "tools", "view"]
const MENU_SIZES = ["icon", "strip", "open"]
const allMenus = (size) => Object.fromEntries(MENU_NAMES.map((name) => [name, size]))
function readMenuSizes() {
	// The timer and "Today" are there to remind me (#2489): open until I fold them.
	const sizes = { ...allMenus(readFlag(SIDEBAR_KEY, false) ? "open" : "strip"), timer: "open", today: "open" }
	try {
		const stored = JSON.parse(localStorage.getItem(MENUS_KEY) || "{}")
		for (const name of MENU_NAMES) if (MENU_SIZES.includes(stored?.[name])) sizes[name] = stored[name]
	} catch {
		// nothing stored, or not ours
	}
	return sizes
}
const wideSizes = ref(readMenuSizes())
// Below 800 px (#2447): single icons; unfolded they lie over the map until the next press on the map
// or a cockpit opens. The stored sizes stay for wide windows.
const NARROW_PX = 800
const narrow = computed(() => viewport.width < NARROW_PX)
const narrowSizes = ref(allMenus("icon"))
function foldNarrowMenus() {
	if (Object.values(narrowSizes.value).some((size) => size !== "icon")) narrowSizes.value = allMenus("icon")
}
watch(narrow, foldNarrowMenus)
// In a meeting's tiles an open menu lies over the video and its buttons: each meeting starts with
// strips. What I open there is for that meeting only.
const callSizes = ref(meetingSizes(wideSizes.value))
watch(inTiles, (on) => on && (callSizes.value = meetingSizes(wideSizes.value)), { flush: "sync" })
const menuSizes = computed(() => {
	if (narrow.value) return narrowSizes.value
	return inTiles.value ? callSizes.value : wideSizes.value
})
function setMenuSize(name, size) {
	if (narrow.value) {
		narrowSizes.value = { ...narrowSizes.value, [name]: size }
		return
	}
	if (inTiles.value) {
		callSizes.value = { ...callSizes.value, [name]: size }
		return
	}
	wideSizes.value = { ...wideSizes.value, [name]: size }
	try {
		localStorage.setItem(MENUS_KEY, JSON.stringify(wideSizes.value))
	} catch {
		// private window: as before after a reload
	}
}
/** A menu in its place covers the map's right side; one dragged onto the map covers no side. */
function onMenuCard(name, el, moved) {
	cardInsets.track(`menu-${name}`, moved ? "free" : "right")(el)
	cardInsets.measure()
}
// The timer and "Today" (#2489) sit at the top beside the other menus, one above the other, so they
// count there; in a meeting's tiles they are in the others' column at the right.
const FIRST_MENUS = ["timer", "today"]
const firstCards = shallowRef(Object.fromEntries(FIRST_MENUS.map((name) => [name, { el: null, moved: false }])))
// One function per menu, so a render does not hand the menus new ones.
const firstCard = Object.fromEntries(FIRST_MENUS.map((name) => [name, (el, moved) => (firstCards.value = { ...firstCards.value, [name]: { el, moved } })]))
watch(
	() => [firstCards.value, inTiles.value],
	([cards, tiles]) => {
		for (const name of FIRST_MENUS) {
			const { el, moved } = cards[name]
			cardInsets.track(`menu-${name}`, moved ? "free" : tiles ? "right" : "top")(el)
		}
		cardInsets.measure()
	},
	{ flush: "post" }
)
const FIRST_PX = { icon: 56, strip: 64, open: 288 }
/** What the wider of the two takes from the row at the top, for the bars there. */
const todayWidth = computed(() => {
	const inPlace = inTiles.value ? [] : FIRST_MENUS.filter((name) => !firstCards.value[name].moved)
	return Math.max(0, ...inPlace.map((name) => FIRST_PX[menuSizes.value[name]] + 8))
})
/** What the menus at the right cover, in px from the window's edge. */
const menusCover = computed(() =>
	Math.max(0, ...MENU_NAMES.map((name) => cardInsets.coveredRight[`menu-${name}`] || 0))
)
// The cards' room at the window's sides (#2447): controls anchored left or right sit beside them.
const rootStyle = computed(() => ({
	"--ophice-left-inset": `${CARD_GAP_PX}px`,
	"--ophice-right-inset": `${menusCover.value + CARD_GAP_PX}px`,
	"--ophice-today-width": `${todayWidth.value}px`,
}))

// Who is online and what they show (#2063): chip details, chat menus. No list any more (#2448).
async function loadPeople() {
	if (!me.value) return
	try {
		const data = await call(`${API}.get_people`)
		people.value = data.people || []
		hideDetails.value = Boolean(data.hide_details)
	} catch {
		// the next round tries again
	}
}

/** Someone came, went, moved into an area or set a status: refresh soon, once. */
function peopleChanged() {
	clearTimeout(peopleSoon)
	peopleSoon = setTimeout(loadPeople, 1500)
}

async function setHideDetails(hide) {
	hideDetails.value = hide
	try {
		await call(`${API}.set_hide_details`, { hide: hide ? 1 : 0 })
	} catch (e) {
		hideDetails.value = !hide
		notify.error(errorText(e) || __("The setting could not be saved."))
	}
	loadPeople()
}

function openChatWith(person, event) {
	if (!person?.user || person.user === me.value?.user) return
	// A guest (#2082): no Raven; they can be invited to a customer meeting (#2084).
	if (person.guest) {
		chatWith.value = null
		guestInvite.value = { guest: person, at: { x: event?.clientX ?? 200, y: event?.clientY ?? 200 } }
		return
	}
	// A chip on the map: the list knows more (what they work on).
	const known = people.value.find((p) => p.user === person.user)
	guestInvite.value = null
	chatWith.value = { person: known || person, at: { x: event?.clientX ?? 200, y: event?.clientY ?? 200 } }
}

// --- Finding people (PM, 2026-11-22): a click on a person (list or map) selects them and their
// chip glows; ⌘/Ctrl-click adds or removes one, Shift-click in the list a range. Off the visible
// map, a marker at the edge points to them. Go to flies (or beams) my chip next to them; a
// meeting point is a bouncing pin for me and them. Esc or a click on the empty map clears it.

const GLOW_MS = 2000
const selectedUsers = ref([])
const selectedSet = computed(() => new Set(selectedUsers.value))
let selectAnchor = null
const glows = reactive({})

function glow(user) {
	const started = Date.now()
	glows[user] = started
	setTimeout(() => {
		if (glows[user] === started) delete glows[user]
	}, GLOW_MS)
}

/** The chip of someone I see on the map right now (not away with the page closed, not in the fog). */
function chipOnMap(user) {
	return shownOthers.value.find((o) => o.user === user && !o.offline) || null
}
function isOnMap(user) {
	return Boolean(chipOnMap(user))
}

// People picked in the person search (#2448): name and picture for the dialog of several people, also offline.
const searched = reactive({})
const selectedPeople = computed(() =>
	selectedUsers.value.map(
		(user) => people.value.find((p) => p.user === user) || others.value.find((o) => o.user === user) || searched[user] || { user, full_name: user }
	)
)
const selectedOnMap = computed(() => selectedUsers.value.filter(isOnMap))
// Who of them a chat can take: no guests (they have no Raven); the server leaves out the rest.
const selectedChatUsers = computed(() => selectedPeople.value.filter((p) => !p.guest).map((p) => p.user))

/**
 * A person was clicked. `order`: the users in the list's order (for Shift ranges);
 * `options.menu` false: only select and show them (the folded strip), no chat menu.
 */
function onPersonClick(person, event, order = null, options = {}) {
	// Placing a meeting point: a chip on the map only places it (onViewportClick); a click
	// anywhere else (the list) stops placing and selects as usual.
	if (placingPin.value || placingFlag.value) {
		if (event?.target?.closest?.("[data-testid=other-chip]")) return
		placingPin.value = null
		placingFlag.value = false
	}
	if (!person?.user || person.user === me.value?.user) return
	if (event?.metaKey || event?.ctrlKey) {
		const at = selectedUsers.value.indexOf(person.user)
		if (at >= 0) selectedUsers.value.splice(at, 1)
		else {
			selectedUsers.value.push(person.user)
			glow(person.user)
		}
		selectAnchor = person.user
		chatWith.value = null
		guestInvite.value = null
		return
	}
	if (event?.shiftKey && order && selectAnchor && order.includes(selectAnchor) && order.includes(person.user)) {
		const from = order.indexOf(selectAnchor)
		const to = order.indexOf(person.user)
		const range = order.slice(Math.min(from, to), Math.max(from, to) + 1).filter((user) => user !== me.value?.user)
		selectedUsers.value = [...new Set([...selectedUsers.value, ...range])]
		range.forEach(glow)
		chatWith.value = null
		guestInvite.value = null
		return
	}
	selectedUsers.value = [person.user]
	selectAnchor = person.user
	glow(person.user)
	// While calendars are open, a click shows this person's; a guest has none. It takes the place of a
	// team's calendar too; ⌘/Ctrl-click keeps that one.
	if (calendarGroup.value && !person.guest) {
		calendarGroup.value = null
		calendarPeople.value = calendarChoice.value
	}
	if (options.menu !== false && (!calendarPeople.value || person.guest)) openChatWith(person, event)
}

// --- calendars of the people selected (#2481) ---

// Only fetched when somebody opens it: the map needs none of it.
const CalendarCard = defineAsyncComponent(() => import("../components/CalendarCard.vue"))
const showsCalendars = ref(false)
// Whose the card shows, null while it is closed. It follows the selection, but keeps its people
// when nobody is selected any more: a click on the map must not empty it.
const calendarPeople = ref(null)
const calendarsLeftOut = ref(false)
const calendarChoice = computed(() => selectedPeople.value.filter((p) => !p.guest).slice(0, MAX_PEOPLE))
// By name: the people themselves are new objects with every step they take.
watch(
	() => selectedChatUsers.value.join(" "),
	() => {
		if (calendarPeople.value && calendarChoice.value.length) calendarPeople.value = calendarChoice.value
		calendarsLeftOut.value = selectedChatUsers.value.length + (calendarGroup.value ? 1 : 0) > MAX_PEOPLE
	}
)
function dropCalendar(user) {
	if (calendarGroup.value?.user === user) calendarGroup.value = null
	calendarPeople.value = calendarPeople.value.filter((person) => person.user !== user)
	selectedUsers.value = selectedUsers.value.filter((other) => other !== user)
	if (!calendarsShown.value.length) closeCalendars()
}
function closeCalendars() {
	calendarBeside.value = null
	calendarPeople.value = null
	calendarGroup.value = null
}

// --- calendars of teams and departments (#2482) ---

/** By record, "Team:<name>": { calendar, full_name }. Empty while calendars are switched off. */
const groupCalendars = ref({})
// The team or department in the card, before the people selected (then `calendarPeople` may be empty).
const calendarGroup = ref(null)
// Where the name was that opened the card: it opens without covering it.
const calendarBeside = shallowRef(null)
const calendarsShown = computed(() => [calendarGroup.value, ...(calendarPeople.value || [])].filter(Boolean).slice(0, MAX_PEOPLE))
// Under the fog only what I have cleared, and nothing of what I fly over: it stays to be discovered.
// Also while the map shows all of itself for me to pick the spot of my space: so not `foggy`.
const seesGround = (x, y) => !fog.active.value || fog.isClear(x, y)
const spacesWithCalendar = computed(() =>
	placingPin.value || placingFlag.value ? {} : namedSpaces(shownSpaces.value, groupCalendars.value, seesGround)
)
const spaceCalendar = computed(() => (flying.value ? null : calendarHere(me.value, spaces.value, groupCalendars.value, seesGround)))

/** A click on a space's name or on the button at the edge (`clicked`): this calendar, or none if it is the one shown. */
function toggleGroupCalendar(group, clicked) {
	const next = toggled(calendarGroup.value, group)
	if (!next) return closeCalendars()
	calendarBeside.value = clicked.getBoundingClientRect()
	// Who is selected from here on is added to it with ⌘/Ctrl.
	clearSelection()
	chatWith.value = null
	calendarGroup.value = next
	calendarPeople.value = []
}

/** A result of the search: a person's chip and menu, or a place on the map. */
function onSearchPick(result, at) {
	// A far pick still loading is replaced by this one: only the latest pick glows.
	glowWhenLoaded = null
	if (result.type === "person" || result.type === "guest") showPerson(result, at)
	else showPlace(result)
}

// The place just picked in the search, framed for a moment.
const foundPlace = ref(null)
const FOUND_MS = 2600
let foundTimer = null
let foundCount = 0
onBeforeUnmount(() => clearTimeout(foundTimer))

/** A space, meeting area, flag or meeting point: the map glides there, zoomed so it can be seen. */
function showPlace(place) {
	const x = place.x + place.width / 2
	const y = place.y + place.height / 2
	cardInsets.measure()
	const cam = camera()
	const drawn = place.type === "area" ? !far.value : !middle.value
	const zoom = zoomToShow(place, { zoom: cam.zoom.value, tile: cam.tile.value, view: cam.visible(), drawn })
	if (zoom !== cam.zoom.value) cam.setZoom(zoom)
	lookAt({ x, y })
	// While I meet, the mini map is the camera; the main map goes along, as its view decides which
	// regions are loaded (#2432).
	if (cam !== mainCam) {
		mainCam.followPaused.value = true
		mainCam.centerOn(x, y)
	}
	foundPlace.value = { ...place, key: ++foundCount }
	clearTimeout(foundTimer)
	foundTimer = setTimeout(() => (foundPlace.value = null), FOUND_MS)
}

/**
 * A person found (#2448). Online with a chip on the map: the map glides to them and their menu
 * opens, as a click on them does. Anyone else: their menu with what works without them here (a
 * message, their flag).
 */
function showPerson(person, at) {
	searched[person.user] = { user: person.user, full_name: person.full_name, user_image: person.user_image }
	const chip = chipOnMap(person.user)
	if (chip) lookAt({ x: chip.x + 0.5, y: chip.y + 0.5, person: chip })
	else if (person.presence === "online" && Number.isFinite(person.x) && Number.isFinite(person.y)) {
		// Online, but in a part of the map this page hasn't loaded (#2432): the main map jumps
		// there (also while I meet, when the mini map is the camera), the region watch loads that
		// region with their chip and, from now on, their moves; applyRegions lets the chip glow.
		cardInsets.measure()
		mainCam.followPaused.value = true
		mainCam.centerOn(person.x + 0.5, person.y + 0.5)
		glowWhenLoaded = person.user
		// Not here within a few seconds (gone offline, request failed): no glow later out of nowhere.
		setTimeout(() => glowWhenLoaded === person.user && (glowWhenLoaded = null), GLOW_WAIT_MS)
	}
	onPersonClick({ ...chip, ...person }, at)
}

/** Someone's flag on the map (#2129), or null. */
function flagOf(user) {
	return shownFlags.value.find((f) => f.user === user) || null
}
/** Fly (or beam) next to someone's flag: where to find them when they are not here. */
function goToFlag(user, mode = "fly") {
	const flag = flagOf(user)
	if (!me.value || !flag) return
	chatWith.value = null
	travelTo(spotNear([{ x: flag.x + 0.5, y: flag.y + 0.5 }]), mode)
}

function clearSelection() {
	selectedUsers.value = []
	guestInvite.value = null
	selectAnchor = null
}

/** A click on the map: sets the meeting point while placing one; on empty ground it clears the selection. */
function onViewportClick(event) {
	if (placingPin.value) {
		placePin(event)
		return
	}
	if (placingFlag.value) {
		placingFlag.value = false
		flagAim.value = null
		plantFlag(cellFromPoint(event.clientX, event.clientY))
		return
	}
	if (event.target.closest?.("[data-testid=other-chip], [data-testid=my-chip], [data-no-pan], button")) return
	if (!event.metaKey && !event.ctrlKey && !event.shiftKey) clearSelection()
}

/** Walking with the right button is possible right now (not in the meeting view or a map tool). */
function canWalkByMouse() {
	return Boolean(me.value) && !meetingArea.value && !editingAreas.value && !adjustingBackground.value && !placingPin.value && !placingFlag.value
}

/**
 * A right click on the map (#2311): on empty ground my chip walks there, Shift runs. The
 * browser's menu stays on my chip, buttons, inputs and the panels on the map; elsewhere on the
 * map the right button walks, so its menu does not open there.
 */
function onViewportContextMenu(event) {
	if (keepsContextMenu(event.target)) return
	event.preventDefault()
	const gesture = walkGesture(event, rightDown)
	rightDown = null
	if (!gesture || !canWalkByMouse()) return
	const cam = camera()
	const box = event.currentTarget.getBoundingClientRect()
	const spot = spotAt(event.clientX - box.left, event.clientY - box.top, {
		panX: cam.pan.x,
		panY: cam.pan.y,
		originX: cam.origin.value.x,
		originY: cam.origin.value.y,
		tile: cam.tile.value,
	})
	const run = runsByRightClick(event, gesture)
	if (spot) walkTo(spot, run)
}

/** A right click on someone's chip: walk up to them; the walk stops next to them (#2311). */
function onChipContextMenu(other, event) {
	event.preventDefault()
	event.stopPropagation()
	const gesture = walkGesture(event, rightDown)
	rightDown = null
	if (!gesture || !canWalkByMouse()) return
	walkTo({ x: other.x, y: other.y }, runsByRightClick(event, gesture))
}

// Edge markers: everyone off the visible map (PM, 2026-11-23), and the meeting points. The
// selected and the ones glowing right now stand out. The farther away, the smaller the marker.
// They lie on the line from my chip (utils/edgeMarkers.js). Everyone keeps their own marker, also
// when many are in the same direction: a number on a person means messages or tasks (PM, 2026-12-23).
// Tiles beyond the edge at which a marker reaches its smallest size.
const EDGE_FAR_TILES = 30
const EDGE_MIN_SCALE = 0.45
const EDGE_MIN_SCALE_PICKED = 0.75

const edgeMarkers = computed(() => {
	if (!me.value || meetingArea.value || !tile.value) return []
	// Along the window's edge (#2449), beside the small cards there, never further in because of
	// them (PM, 2026-12-23).
	const { insets, blocks } = cardInsets.edge.value
	const part = visibleRect(view, insets)
	const { width, height } = part
	if (!width || !height) return []
	const targets = []
	// Mine too: the menu on my chip stays one click away when I look around.
	const mine = me.value
	targets.push({ key: mine.user, kind: "me", x: mine.x + 0.5, y: mine.y + 0.5, person: mine, picked: true, title: __("You are over there: click for your menu") })
	for (const chip of others.value) {
		// Never someone I have not met (#2485): the marker would tell where they are.
		if (chip.offline || !fog.knows(chip.user)) continue
		const picked = selectedSet.value.has(chip.user) || Boolean(glows[chip.user])
		targets.push({ key: chip.user, kind: "person", x: chip.x + 0.5, y: chip.y + 0.5, person: chip, picked, title: chip.full_name })
	}
	for (const pin of visiblePins.value) {
		targets.push({ key: `pin:${pin.by}`, kind: "pin", x: pin.x + 0.5, y: pin.y + 0.5, hue: ringHue(pin.by), title: __("Meeting point · {0}", [pin.by_name]) })
	}
	const origin = edgeOrigin(part, mainCam.toView(me.value.x + 0.5, me.value.y + 0.5))
	const placed = []
	for (const target of targets) {
		const at = mainCam.toView(target.x, target.y)
		if (isInside(part, at)) continue
		const spot = edgeSpot(part, origin, at)
		// How far beyond the edge, in tiles: the farther, the smaller.
		const far = Math.hypot(at.x - spot.x, at.y - spot.y) / tile.value
		const min = target.picked || target.kind === "pin" ? EDGE_MIN_SCALE_PICKED : EDGE_MIN_SCALE
		const scale = Math.max(min, 1 - ((1 - min) * far) / EDGE_FAR_TILES)
		placed.push({ ...target, at, spot, far, scale })
	}
	const spots = lineUpAtEdge(part, placed, blocks)
	const levels = stackAtEdge(placed)
	return placed.map((target, i) => ({ ...target, spot: spots[i], level: levels[i] }))
})

/**
 * A click on a marker: like a click on the person's chip, the map stays where it is (PM,
 * 2026-12-23). A meeting point has no menu: the view goes there, and so it does for a person while
 * I place a pin or my flag, to place it near them.
 */
function onEdgeMarker(marker, event) {
	if (marker.kind === "pin" || placingPin.value || placingFlag.value) return lookAt(marker)
	// A click by Enter or Space has no place (detail 0, at 0/0): the menu opens at the marker.
	const { metaKey, ctrlKey } = event
	const at = event.detail ? event : { clientX: marker.spot.x, clientY: marker.spot.y, metaKey, ctrlKey }
	if (marker.kind === "me") toggleStatus(at)
	else onPersonClick(marker.person, at)
}

/** Look at someone (or a pin) off the visible map: the view glides there; my next step brings it back. */
function lookAt(target) {
	// A card may have been dragged since it last changed size: read where the cards are now.
	cardInsets.measure()
	const cam = camera()
	cam.followPaused.value = true
	cam.springing.value = true
	cam.centerOn(target.x, target.y)
	setTimeout(() => (cam.springing.value = false), 450)
	if (target.person) glow(target.person.user)
}

// --- Go to: fly (with wings, over everyone) or beam (at once) to a free spot next to them.

const FLY_TILES_PER_SECOND = 14
const FLY_MIN_MS = 500
const FLY_MAX_MS = 2600
let travel = null

function occupied(x, y) {
	return others.value.some((o) => !o.offline && Math.hypot(o.x - x, o.y - y) < MIN_DISTANCE + 0.2)
}

/** A free spot next to these points (their middle), on the side facing me; the middle itself for a pin. */
function spotNear(points, { first = 1.1 } = {}) {
	const cx = points.reduce((sum, p) => sum + p.x, 0) / points.length
	const cy = points.reduce((sum, p) => sum + p.y, 0) / points.length
	const maxX = me.value.cols - 1
	const maxY = me.value.rows - 1
	const facing = Math.atan2(me.value.y - cy, me.value.x - cx) || 0
	for (let radius = first; radius <= 6; radius += 0.6) {
		const steps = radius ? 16 : 1
		for (let k = 0; k < steps; k++) {
			// Alternating around the side facing me: 0, +1, −1, +2, −2 …
			const angle = facing + (k % 2 ? 1 : -1) * Math.ceil(k / 2) * ((2 * Math.PI) / steps)
			const x = cx + Math.cos(angle) * radius
			const y = cy + Math.sin(angle) * radius
			if (x < 0 || y < 0 || x > maxX || y > maxY) continue
			if (!occupied(x, y)) return { x, y }
		}
	}
	return { x: Math.max(0, Math.min(maxX, cx)), y: Math.max(0, Math.min(maxY, cy)) }
}

function goTo(users, mode = "fly") {
	const chips = users.map(chipOnMap).filter(Boolean)
	if (!me.value || !chips.length) {
		toast({ title: __("Not on the map right now."), icon: "info" })
		return
	}
	travelTo(spotNear(chips), mode)
}

function goToPin(pin) {
	travelTo(spotNear([pin], { first: 0 }), "fly")
}

function travelTo(spot, mode) {
	if (!me.value || lifting) return
	// Someone inside an area closed to me (#2442): no way in, so no flight that stops at its wall.
	if (inWall(walls.value, spot.x, spot.y)) {
		toast({ title: __("You may not enter this area."), icon: "lock" })
		return
	}
	chatWith.value = null
	stopTravel()
	stopWalk()
	backFromStatus()
	held.clear()
	tapped.clear()
	jump = null
	jumping.value = false
	if (mode === "beam") {
		moveTo(spot.x, spot.y)
		playBeam(me.value.user)
		camera().place(me.value.x, me.value.y)
		clearTimeout(sendTimer)
		sendTimer = null
		lastSent = performance.now()
		call(`${API}.move`, { x: round(me.value.x), y: round(me.value.y), beam: 1 }).catch(() => {})
		land()
		return
	}
	const from = { x: me.value.x, y: me.value.y }
	const distance = Math.hypot(spot.x - from.x, spot.y - from.y)
	if (distance < 0.05) return
	lastDir = [(spot.x - from.x) / distance, (spot.y - from.y) / distance]
	flying.value = true
	moving.value = true
	travel = { from, to: spot, started: performance.now(), ms: Math.max(FLY_MIN_MS, Math.min(FLY_MAX_MS, (distance / FLY_TILES_PER_SECOND) * 1000)), frame: null }
	travel.frame = requestAnimationFrame(travelStep)
}

function travelStep(now) {
	if (!travel || !me.value) return
	const t = Math.min(1, (now - travel.started) / travel.ms)
	// Ease in and out: lifts off, glides, sets down.
	const e = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2
	moveTo(travel.from.x + (travel.to.x - travel.from.x) * e, travel.from.y + (travel.to.y - travel.from.y) * e)
	camera().followChip(me.value.x, me.value.y)
	queueMove()
	if (t < 1) {
		travel.frame = requestAnimationFrame(travelStep)
		return
	}
	travel = null
	moving.value = false
	land()
}

/** A key takes over: the chip comes down where it is. */
function stopTravel(landHere = false) {
	if (!travel) return
	cancelAnimationFrame(travel.frame)
	travel = null
	moving.value = false
	if (landHere) land()
}

// --- Meeting points: a pin for me and the people I chose (one per person who sets it).

const ARRIVED_TILES = 2
const pins = ref([])
// The people to meet while I choose the spot, or null.
const placingPin = ref(null)

/** Go to from the guest's dialog, which closes. */
function goToGuest(mode) {
	const { user } = guestInvite.value.guest
	guestInvite.value = null
	goTo([user], mode)
}

function startPinPlacing(users) {
	chatWith.value = null
	placingPin.value = users.filter((user) => !people.value.find((p) => p.user === user)?.guest && !others.value.find((o) => o.user === user)?.guest)
	if (!placingPin.value.length) placingPin.value = null
}

async function placePin(event) {
	const users = placingPin.value
	placingPin.value = null
	const cam = camera()
	if (!cam.tile.value || !me.value) return
	const box = event.currentTarget.getBoundingClientRect()
	const x = (event.clientX - box.left - cam.pan.x - cam.origin.value.x) / cam.tile.value - 0.5
	const y = (event.clientY - box.top - cam.pan.y - cam.origin.value.y) / cam.tile.value - 0.5
	try {
		upsertPin(await call(`${API}.set_meeting_pin`, { users, x: round(x), y: round(y) }))
	} catch (e) {
		notify.error(errorText(e) || __("The meeting point could not be set."))
	}
}

function upsertPin(pin) {
	if (!pin?.by) return
	const known = pins.value.some((p) => p.by === pin.by && p.until === pin.until)
	pins.value = [...pins.value.filter((p) => p.by !== pin.by), pin]
	if (!known && pin.by !== me.value?.user) toast({ title: __("{0} set a meeting point", [pin.by_name]), icon: "map-pin" })
}

function onPinRemoved(message) {
	pins.value = pins.value.filter((p) => p.by !== message?.by)
}

async function removePin() {
	onPinRemoved({ by: me.value?.user })
	await call(`${API}.remove_meeting_pin`).catch(() => {})
}

function positionOf(user) {
	// Also someone I have not met (#2485): the pin counts them as arrived.
	return user === me.value?.user ? me.value : others.value.find((o) => o.user === user && !o.offline) || null
}
function everyoneArrived(pin) {
	return pin.users.every((user) => {
		const chip = positionOf(user)
		return chip && Math.hypot(chip.x - pin.x, chip.y - pin.y) <= ARRIVED_TILES
	})
}
const visiblePins = computed(() => (me.value ? pins.value.filter((pin) => pin.until * 1000 > clock.value && !everyoneArrived(pin)) : []))
// My own pin: once everyone is there, it goes away for all.
watch(
	() => pins.value.find((pin) => pin.by === me.value?.user && everyoneArrived(pin)),
	(pin) => pin && removePin()
)

function pinStyle(pin) {
	return {
		width: `${tile.value}px`,
		height: `${tile.value}px`,
		transform: atTile(pin.x, pin.y),
		"--pin-hue": ringHue(pin.by),
	}
}

// --- My flag (#2129, #2130): planted from my chip's dialog (click then click, or drag and drop),
// moved by dragging it on the map, dressed and taken down from its menu.

const viewportEl = ref(null)
const flags = ref([])
// How my flag looks while it waits in my dialog; it keeps its look when taken down.
const flagLook = ref({ color: "red", pattern: "plain" })
const placingFlag = ref(false)
const draggingFlag = ref(false)
const flagAim = ref(null)
const flagMenuOpen = ref(false)
// The placing hint moved to the bottom left (the mouse went over it).
const flagHintDocked = ref(false)
const myFlag = computed(() => flags.value.find((f) => f.user === me.value?.user) || null)
const flagGhost = computed(() => {
	if (!flagAim.value || !me.value) return null
	return {
		...flagAim.value,
		color: myFlag.value?.color || flagLook.value.color,
		pattern: myFlag.value?.pattern || flagLook.value.pattern,
		blocked: Boolean(flagBlocked(flagAim.value, { areas: areas.value, flags: flags.value, user: me.value.user })),
	}
})

/** The cell of the grid under a point of the screen, or null. */
function cellFromPoint(clientX, clientY) {
	const cam = camera()
	const box = viewportEl.value?.getBoundingClientRect()
	if (!box || !cam.tile.value || !me.value) return null
	const x = (clientX - box.left - cam.pan.x - cam.origin.value.x) / cam.tile.value
	const y = (clientY - box.top - cam.pan.y - cam.origin.value.y) / cam.tile.value
	return cellAt(x, y, me.value.cols, me.value.rows)
}

/** My flag is being dragged out of my chip's dialog; the dialog goes when the flag is planted. */
function onFlagDrag(on) {
	draggingFlag.value = on
}
function startFlagPlacing() {
	statusOpen.value = false
	chatWith.value = null
	placingPin.value = null
	placingFlag.value = true
	flagAim.value = null
	flagHintDocked.value = false
}

function onViewportMove(event) {
	camera().onPointerMove(event)
	if (placingFlag.value) flagAim.value = cellFromPoint(event.clientX, event.clientY)
}

function onFlagDragOver(event) {
	if (!draggingFlag.value) return
	event.preventDefault()
	if (event.dataTransfer) event.dataTransfer.dropEffect = "move"
	flagAim.value = cellFromPoint(event.clientX, event.clientY)
}
function onFlagDragLeave(event) {
	if (draggingFlag.value && !viewportEl.value?.contains(event.relatedTarget)) flagAim.value = null
}
function onFlagDrop(event) {
	if (!draggingFlag.value) return
	event.preventDefault()
	// Here too: planted, the row I dragged is gone, and its `dragend` never reaches the dialog.
	onFlagDrag(false)
	placingFlag.value = false
	flagAim.value = null
	// Refused, or the drag was cancelled: the dialog stays, to try again from there.
	if (plantFlag(cellFromPoint(event.clientX, event.clientY))) statusOpen.value = false
}

function upsertFlag(flag) {
	if (!flag?.user) return
	flags.value = [...flags.value.filter((f) => f.user !== flag.user), flag]
}

// `previous` is my flag as it was before the optimistic update (null: none planted), so a
// refusal can put it back. Only my own entry is restored: other people's flags may have
// changed meanwhile through realtime and must stay as they are.
async function saveFlag(args, { thump = false, previous = null } = {}) {
	try {
		const flag = await call(`${API}.set_my_flag`, args)
		upsertFlag(flag)
		// A soft thump as it goes into the ground (PM, 2026-11-27): for me only; the bell mutes it.
		if (thump) encounterAlert.thump()
	} catch (e) {
		const mine = me.value?.user
		flags.value = [...flags.value.filter((f) => f.user !== mine), ...(previous ? [previous] : [])]
		toast({ title: errorText(e) || __("Your flag could not be planted."), icon: "alert-circle" })
	}
}

// True when the spot is free and the flag stands there.
function plantFlag(cell) {
	if (!cell || !me.value) return false
	const why = flagBlocked(cell, { areas: areas.value, flags: flags.value, user: me.value.user })
	if (why) {
		toast({ title: why === "area" ? __("A flag can't stand inside an area.") : __("There is already a flag on this spot."), icon: "alert-circle" })
		return false
	}
	// Planted where it lands right away; the server's answer (or its refusal) follows.
	const previous = myFlag.value || null
	upsertFlag({ ...(myFlag.value || flagLook.value), user: me.value.user, full_name: me.value.full_name, ...cell })
	saveFlag({ x: cell.x, y: cell.y }, { thump: true, previous })
	return true
}

function moveFlag(cell) {
	flagAim.value = null
	if (!cell || (myFlag.value && cell.x === myFlag.value.x && cell.y === myFlag.value.y)) return
	plantFlag(cell)
}

function setFlagLook(look) {
	if (!myFlag.value) return
	const previous = myFlag.value
	upsertFlag({ ...myFlag.value, ...look })
	saveFlag(look, { previous })
}

async function takeDownFlag() {
	flagMenuOpen.value = false
	const before = flags.value
	if (myFlag.value) flagLook.value = { color: myFlag.value.color, pattern: myFlag.value.pattern }
	flags.value = flags.value.filter((f) => f.user !== me.value?.user)
	try {
		await call(`${API}.take_down_my_flag`)
	} catch (e) {
		flags.value = before
		toast({ title: errorText(e) || __("Your flag could not be taken down."), icon: "alert-circle" })
	}
}

function nameOf(user) {
	if (user === me.value?.user) return me.value.full_name
	return others.value.find((o) => o.user === user)?.full_name || user
}

function setAreas(list) {
	areas.value = list || []
	// An area just closed to me (#2442): the people inside are no longer mine to see.
	if (walls.value.length) others.value = others.value.filter((o) => o.dummy || !inWall(walls.value, o.x, o.y))
	// The area I am meeting in was changed or deleted by someone.
	if (meetingArea.value) {
		const same = areas.value.find((a) => a.name === meetingArea.value.name)
		if (!same || same.call_id !== meetingArea.value.call_id || same.jitsi_domain !== meetingArea.value.jitsi_domain) {
			// A popped-out call would stay in the old room.
			if (poppedOut.value) {
				closeMeetingWindow()
				poppedOut.value = null
			}
			meetingArea.value = null
		} else meetingArea.value = { ...same, jitsi_room: meetingArea.value.jitsi_room, call_error: meetingArea.value.call_error }
	}
}

async function saveArea(values) {
	try {
		await call(`${API}.save_area`, {
			name: values.name || null,
			title: values.title,
			meeting_url: values.meeting_url,
			x: values.x,
			y: values.y,
			width: values.width,
			height: values.height,
			shape: values.shape || "Rectangle",
			points: values.shape === "Polygon" ? JSON.stringify(values.points || []) : null,
			chat_mode: values.chat_mode || "Saved",
			kind: values.kind || "Meeting",
			cockpit: values.cockpit || "",
			// Only from the dialog: moving or resizing a space keeps its channel.
			...("raven_channel" in values ? { raven_channel: values.raven_channel || "" } : {}),
			// Only from the dialog (#2439): moving or resizing keeps the dates.
			...("start_date" in values ? { start_date: values.start_date || "", end_date: values.end_date || "" } : {}),
			// Only from the dialog, for who may change it (#2442): moving or resizing keeps who may enter.
			...(values.access ? { who_may_enter: values.access.who, enter_roles: JSON.stringify(values.access.roles || []) } : {}),
			// Only from the dialog (#2493): moving or resizing keeps the project.
			...("timesheet_project" in values ? { timesheet_project: values.timesheet_project } : {}),
		})
		refreshOffer()
	} catch (e) {
		throw new Error(errorText(e) || __("The area could not be saved."))
	}
}

/** An area dragged to a new place or size in edit mode: saved at once, for everyone. */
async function reshapeArea(area, rect) {
	try {
		await saveArea({ ...area, ...rect })
	} catch (e) {
		// The server refused (for example an overlap): the area stays where it was.
		toast({ title: e.message, icon: "alert-circle" })
	}
}

async function deleteArea(area) {
	try {
		await call(`${API}.delete_area`, { name: area.name })
	} catch (e) {
		throw new Error(errorText(e) || __("The area could not be deleted."))
	}
}

// --- Chats that can still be burned (#2057): kept unless both burn them (PM, 2026-12-23).

const notices = reactive({})
const noticeList = computed(() => Object.values(notices))
// Only these wait for me: the other one wants to burn the chat.
const burnQuestions = computed(() => noticeList.value.filter((n) => n.burn_by_peer && !n.burn_by_me && !n.state))
const now = ref(Date.now())
let nowTimer = null

// --- Status (#2053): be right back / away with a note and a return time.

const AWAY_GRACE_MS = 3600 * 1000
const statusOpen = ref(false)
// Where I clicked my chip: the dialog opens beside it.
const statusAt = ref({ x: 0, y: 0 })

/** @param {Event | {clientX: number, clientY: number}} event  a click or Enter on my chip, or a place */
function toggleStatus(event) {
	if (statusOpen.value) {
		statusOpen.value = false
		return
	}
	chatWith.value = null
	// From the keyboard or a screen reader there is no pointer (`detail` is 0): beside the chip itself.
	const chip = event.detail === 0 ? event.currentTarget.getBoundingClientRect() : null
	statusAt.value = chip ? { x: chip.right, y: chip.top } : { x: event.clientX, y: event.clientY }
	statusOpen.value = true
}
// For "back in 20 minutes": a slow clock is enough.
const clock = ref(Date.now())
const clockTimer = setInterval(() => (clock.value = Date.now()), 30000)
let statusClearing = null

const statusChips = computed(() => {
	if (!me.value) return []
	return [me.value, ...shownOthers.value].filter((chip) => chip.status)
})

function tagStyle(chip) {
	// Above the chip, clear of its ring; towards the map's edges the tag shifts inwards (the tail
	// keeps pointing at the chip), so it is never cut off.
	const share = Math.round(10 + (80 * chip.x) / Math.max(1, me.value.cols - 1))
	return {
		left: "0px",
		top: "0px",
		"--tail": `${share}%`,
		transform: `translate(${(chip.x + 0.5) * tile.value}px, ${(chip.y - 0.12) * tile.value}px) translate(-${share}%, -100%)`,
	}
}

// --- Channel spaces: a space's Raven channel on the map, in a chat box.

const channelChats = useChannelSpaces(socket, {
	me: () => me.value,
	watching: () => !document.hidden && Boolean(channelOpen.value || meetingArea.value?.has_channel),
})
// Spaces with a Raven channel, of any kind.
// Only those whose channel I may read (the server lists those): no empty box for the others.
const channelAreas = computed(() => areas.value.filter((a) => a.has_channel && channelChats.spaces.value[a.name]))
/** The channel space a chip stands in, or null. */
function channelSpaceOf(chip) {
	if (!chip) return null
	return channelAreas.value.find((a) => contains(a, chip.x + 0.5, chip.y + 0.5)) || null
}
const myChannelSpace = computed(() => channelSpaceOf(me.value))
const iAmInChannelSpace = computed(() => Boolean(myChannelSpace.value))
// The chat shown: the channel space I stand in (none outside them).
const shownChannel = computed(() => (myChannelSpace.value && channelChats.spaces.value[myChannelSpace.value.name]) || null)
const shownMessages = computed(() => shownChannel.value?.messages || [])
const shownTitle = computed(() => shownChannel.value?.title || "")
/** Someone in a chat's list of people, as PersonChip shows them: with their status while on the map. */
function chatPerson(person) {
	const chip = person.user === me.value?.user ? me.value : others.value.find((o) => o.user === person.user)
	const online = Boolean(chip) && !chip.offline
	return { user: person.user, full_name: person.full_name, image: person.user_image, online, status: (online && chip.status) || null }
}
// Who stands in the channel space with me, me last.
const peopleHere = computed(() => {
	const space = myChannelSpace.value
	if (!space) return []
	return [...others.value, me.value].filter((chip) => chip && !chip.offline && channelSpaceOf(chip)?.name === space.name).map(chatPerson)
})
/** A click on them in the list: as on their chip on the map. */
function onChatPersonClick(person, event) {
	const chip = others.value.find((o) => o.user === person.user)
	onPersonClick(chip || { user: person.user, full_name: person.full_name, user_image: person.image }, event)
}
/** The open thread, if it belongs to this space's chat. */
const threadIn = (area) => (area && channelChats.thread.value?.area === area ? channelChats.thread.value : null)
// Out of the space (or into another): its open thread closes with it.
watch(
	() => [myChannelSpace.value?.name || null, meetingArea.value?.name || null],
	([space, meeting]) => {
		const open = channelChats.thread.value?.area
		if (open && open !== space && open !== meeting) channelChats.closeThread()
	}
)
const sendToChannel = (text, extra) => (shownChannel.value ? channelChats.send(shownChannel.value.area, text, extra) : false)
// Who "@" offers in a space's chat (#2476): the colleagues on the map; the server tags only those who may read it.
const colleaguesOnMap = computed(() => [...others.value, me.value].filter((chip) => chip && !chip.guest).map(chatPerson))
// A channel space drawn, given a channel, renamed or removed: load the chats again. Asks the areas,
// not the loaded chats: a new one isn't among those yet.
watch(
	() => areas.value.filter((a) => a.has_channel).map((a) => `${a.name}:${a.title}`).join(),
	() => channelChats.reload()
)
onBeforeUnmount(() => channelChats.stop())
// The chat with the people selected (#2467): any Raven channel I may read, in its own box.
const selectionChat = useSelectionChat(socket, { me: () => me.value })
onBeforeUnmount(() => selectionChat.stop())

// Whether guests see my name and photo (#2443): off by default, from the status menu.
const nameToGuests = ref(false)
// Only offered while guests walk the open floor (Ophice Settings).
const guestsOpenFloor = ref(false)
async function setNameToGuests(on) {
	nameToGuests.value = on
	try {
		await call(`${API}.set_name_to_guests`, { on: on ? 1 : 0 })
	} catch (e) {
		nameToGuests.value = !on
		notify.error(errorText(e) || __("The setting could not be saved."))
	}
}

// The timer's menu reminds me of my timer (#2494). Off until the page knows my switch.
const timerReminders = ref(false)
async function setTimerReminders(on) {
	timerReminders.value = on
	try {
		await call(`${API}.set_timer_reminders`, { on: on ? 1 : 0 })
	} catch (e) {
		timerReminders.value = !on
		notify.error(errorText(e) || __("The setting could not be saved."))
	}
}

async function saveStatus(values) {
	try {
		me.value.status = await call(`${API}.set_status`, values)
	} catch (e) {
		throw new Error(errorText(e) || __("The status could not be set."))
	}
}

/** Moving means I'm back: the status goes. Resolves once the server knows. */
function backFromStatus() {
	if (statusClearing) return statusClearing
	if (!me.value?.status) return Promise.resolve()
	me.value.status = null
	statusClearing = call(`${API}.set_status`, { kind: "" })
		.catch(() => {})
		.finally(() => (statusClearing = null))
	return statusClearing
}

function onRemoteStatus(message) {
	if (!message?.user) return
	if (message.user === me.value?.user) {
		// Set in another tab of mine.
		me.value.status = message.status || null
		return
	}
	const other = others.value.find((o) => o.user === message.user)
	if (!other) return
	other.status = message.status || null
	if (other.offline && !other.status) others.value = others.value.filter((o) => o !== other)
}

function partFrom(user) {
	const encounter = encounterByUser.get(user)
	if (!encounter) return
	encounterByUser.delete(user)
	call(`${API}.part_encounter`, { encounter })
		.then((notice) => notice && upsertNotice(notice))
		.catch(() => {})
}

function upsertNotice(notice) {
	if (!notice?.encounter) return
	const existing = notices[notice.encounter]
	if (existing?.state) return // already burned
	const fields = {
		encounter: notice.encounter,
		with: notice.with,
		full_name: notice.full_name,
		user_image: notice.user_image,
		deadline: Date.now() + notice.burn_in * 1000,
		total: notice.total,
		burn_by_me: notice.burn_by_me,
		burn_by_peer: notice.burn_by_peer,
	}
	if (existing) Object.assign(existing, fields)
	else notices[notice.encounter] = reactive({ ...fields, state: "", busy: false, finishAsked: false })
	startClock()
}

/** The chat is settled: "kept" (nothing to see any more), "burned" (said for a moment), or not known. */
function finishNotice(encounter, state) {
	const notice = notices[encounter]
	for (const [user, open] of encounterByUser) if (open === encounter) encounterByUser.delete(user)
	for (const bubble of Object.values(bubbles)) if (bubble.encounter === encounter) delete bubbles[bubble.user]
	if (!notice || notice.state) return
	if (state === "burned") {
		notice.state = state
		setTimeout(() => delete notices[encounter], 4000)
		return
	}
	// I wanted to burn it and the answer was no, or none came: I should know it still exists.
	if (state === "kept" && notice.burn_by_me) toast({ title: __("Your chat with {0} is kept.", [notice.full_name]), icon: "message-circle" })
	delete notices[encounter]
}

async function answerBurn(notice, burn) {
	notice.busy = true
	const wanted = notice.burn_by_me
	// Before the call: the "kept" event can be faster than its reply, and my own "Keep" needs no message.
	if (!burn) notice.burn_by_me = false
	try {
		const result = await call(`${API}.answer_burn`, { encounter: notice.encounter, burn: burn ? 1 : 0 })
		if (result?.state === "asked") notice.burn_by_me = true
		else finishNotice(notice.encounter, result?.state)
	} catch (e) {
		notice.burn_by_me = wanted
		toast({ title: errorText(e) || __("Your answer could not be saved."), icon: "alert-circle" })
		// Settled meanwhile, and the page missed it: nothing left to answer.
		if (e?.exc_type === "ValidationError") finishNotice(notice.encounter, null)
	} finally {
		notice.busy = false
	}
}

// The countdown: at zero the page asks the server to keep the chat (the scheduler does it for closed tabs).
function startClock() {
	if (nowTimer) return
	now.value = Date.now()
	nowTimer = setInterval(() => {
		now.value = Date.now()
		for (const notice of Object.values(notices)) {
			if (!notice.state && !notice.finishAsked && notice.deadline <= now.value) {
				notice.finishAsked = true
				// Whatever the answer: nothing left to decide here. A failed try is the scheduler's.
				call(`${API}.finish_if_due`, { encounter: notice.encounter })
					.catch(() => null)
					.then((result) => {
						// Not done: we met again, and that chat is open.
						if (result?.done === false) delete notices[notice.encounter]
						else finishNotice(notice.encounter, result?.state)
					})
			}
		}
		if (!Object.keys(notices).length) {
			clearInterval(nowTimer)
			nowTimer = null
		}
	}, 1000)
}

// --- Meeting chats waiting for me elsewhere on the map (#2066): grace time or a vote.

const batchNotices = ref([])
const batchBusy = reactive({})
const dismissedBatches = reactive(new Set())
// The area I'm in shows its batches in its own chat; the rest come here.
const batchNoticeList = computed(() =>
	batchNotices.value.filter((n) => n.area !== meetingArea.value?.name && !dismissedBatches.has(n.name))
)

async function loadBatchNotices() {
	try {
		const rows = await call(`${API}.get_batch_notices`)
		const loadedAt = Date.now()
		batchNotices.value = (rows || []).map((row) => ({ ...row, loadedAt }))
	} catch {
		// Not critical: the next change brings them.
	}
}

let batchNoticeTimer = null
function onAreaBatches() {
	clearTimeout(batchNoticeTimer)
	batchNoticeTimer = setTimeout(loadBatchNotices, 300)
}

async function voteBatch(notice, choice) {
	batchBusy[notice.name] = choice
	try {
		await call(`${API}.vote_batch`, { batch: notice.name, vote: choice })
		if (choice === "Keep" && !notice.vote_until) dismissedBatches.add(notice.name)
	} catch (e) {
		toast({ title: e?.messages?.[0] || __("Your vote could not be saved."), icon: "alert-circle" })
	} finally {
		delete batchBusy[notice.name]
		loadBatchNotices()
	}
}

const NOTICE_EVENTS = [
	[
		"ophice_guest_invite_answer",
		(m) =>
			toast({
				title: m?.accepted
					? __("{0} accepted and is on the way to {1}.", [m.guest, m.area_title])
					: __("{0} declined the invite to {1}.", [m.guest, m.area_title]),
				icon: m?.accepted ? "check" : "x",
			}),
	],
	["ophice_guest_chat", (payload) => onGuestChat(payload)],
	["ophice_area_batches", onAreaBatches],
	["ophice_burn_notice", upsertNotice],
	["ophice_burn_vote", upsertNotice],
	["ophice_burn_cancel", (m) => delete notices[m?.encounter]],
	["ophice_kept", (m) => finishNotice(m?.encounter, "kept")],
	["ophice_burned", (m) => finishNotice(m?.encounter, "burned")],
]

// --- My presence.

let lastSent = 0
let sendTimer = null

function sendMove() {
	clearTimeout(sendTimer)
	sendTimer = null
	lastSent = performance.now()
	if (!me.value) return
	call(`${API}.move`, { x: round(me.value.x), y: round(me.value.y) }).catch(() => {})
}

// Leading and trailing: the first step goes out at once, the final spot always arrives.
function queueMove() {
	const wait = SEND_MOVE_EVERY_MS - (performance.now() - lastSent)
	if (wait <= 0) sendMove()
	else if (!sendTimer) sendTimer = setTimeout(sendMove, wait)
}

let beatOnce = false
function heartbeat() {
	if (!me.value) return
	const first = !beatOnce
	beatOnce = true
	const sent = { x: round(me.value.x), y: round(me.value.y) }
	call(`${API}.heartbeat`, sent)
		.then((chip) => {
			// Back on the map after dropping off (sleep, lost connection): beamed in again. The
			// first beat after loading is the beam the page already showed.
			if (chip?.beam && !first && me.value && !beams[me.value.user]) playBeam(me.value.user)
			// The server put my chip elsewhere: an area closed to me while I stood in it (#2442).
			// Compared with what was sent, not where the chip is now: it may have walked on meanwhile.
			if (chip && me.value && (Math.abs(chip.x - sent.x) > 0.01 || Math.abs(chip.y - sent.y) > 0.01)) {
				me.value.x = chip.x
				me.value.y = chip.y
				camera().followChip(me.value.x, me.value.y)
				leaveMeetingIfOutside()
			}
		})
		.catch(() => {})
	pruneOthers()
}

// On tab close the component never unmounts: tell the server with a request that outlives the page.
function leaveOnPagehide() {
	stopTravel()
	// Ophice closes: the call in its own window ends with it.
	if (poppedOut.value) closeMeetingWindow()
	try {
		// With the spot it stands on: the delayed save may not have gone out yet (PM, 2026-11-23).
		fetch(`/api/method/${API}.leave`, {
			method: "POST",
			keepalive: true,
			headers: { "X-Frappe-CSRF-Token": window.csrf_token || "", "Content-Type": "application/json" },
			body: JSON.stringify(me.value ? { x: round(me.value.x), y: round(me.value.y) } : {}),
		})
		// The ground cleared in the last moments (#2090).
		if (fog.unsent.size) {
			fetch(`/api/method/${FOG_API}.clear_fog`, {
				method: "POST",
				keepalive: true,
				headers: { "X-Frappe-CSRF-Token": window.csrf_token || "", "Content-Type": "application/json" },
				body: JSON.stringify({ blocks: [...fog.unsent] }),
			})
		}
	} catch {
		// The presence TTL removes the chip anyway.
	}
}

// --- Pings on the mini map (#2074), while a cockpit is open.

const pings = ref([])
const nearMe = new Set()
let pingId = 0
const MAX_PINGS = 6

function addPing(kind, text, extra = {}) {
	// One ping per person and kind: the newest replaces the older one.
	const rest = pings.value.filter((p) => !(extra.user && p.user === extra.user && p.kind === kind))
	const ping = reactive({ id: ++pingId, kind, text, fresh: true, ...extra })
	pings.value = [ping, ...rest].slice(0, MAX_PINGS)
	setTimeout(() => (ping.fresh = false), 2500)
}

function dropPing(id) {
	pings.value = pings.value.filter((p) => p.id !== id)
}

function pingWalkUp(other) {
	addPing("walkup", __("{0} came over to you.", [other.full_name]), { user: other.user, name: other.full_name })
}

/** Someone stops next to my chip while I work in a cockpit. */
function noticeWalkUp(other) {
	if (!props.cockpitOpen || other.guest || other.offline || !me.value) return
	const near = distanceTo(other) < ENCOUNTER_DISTANCE && !inCallArea(me.value) && !inCallArea(other)
	if (near && !nearMe.has(other.user)) pingWalkUp(other)
	if (near) nearMe.add(other.user)
	else nearMe.delete(other.user)
}

function onMeetingMessage(payload) {
	const message = payload?.message
	if (!props.cockpitOpen || !meetingArea.value || payload?.area !== meetingArea.value.name) return
	if (!message || message.owner === me.value?.user) return
	const who = message.author || nameOf(message.owner)
	addPing("meeting", __("{0} in {1}: {2}", [who, meetingArea.value.title, (message.text || "").slice(0, 80)]))
}

// "I'll get back to you in x minutes": my status says so (everyone sees it above my chip), the
// chat with that person gets the line, and I get a reminder when the time is up.
const reminders = new Map()
async function quickReply(ping, minutes) {
	const note = __("I'll get back to you in {0} min", [minutes])
	// The status carries the time, so the bubble above my chip counts down (PM, 2026-11-22).
	const until = new Date(Date.now() + minutes * 60000).toISOString().replace(/\.\d{3}Z$/, "Z")
	try {
		await saveStatus({ kind: "brb", note: __("I'll get back to you"), until, tz: myZone() })
	} catch (e) {
		toast({ title: e.message, icon: "alert-circle" })
		return
	}
	const bubble = bubbles[ping.user]
	if (bubble?.encounter) sendMessage(bubble, note, () => {})
	dropPing(ping.id)
	clearTimeout(reminders.get(ping.user))
	reminders.set(
		ping.user,
		setTimeout(() => {
			reminders.delete(ping.user)
			const text = __("Time to get back to {0}.", [ping.name || nameOf(ping.user)])
			toast({ title: text, icon: "clock" })
			if (props.cockpitOpen) addPing("reminder", text, { user: ping.user })
		}, minutes * 60000)
	)
}

/** A reply typed in a ping, sent without leaving the cockpit: into the chat with that person, or
 *  into the chat of the meeting I stand in. */
async function sendFromPing(ping, text, done) {
	try {
		if (ping.kind === "meeting") {
			const area = meetingArea.value
			if (!area) throw new Error(__("You are no longer in the meeting."))
			if (!GUEST_KINDS.includes(area.kind)) await call(`${API}.send_area_message`, { area: area.name, text })
			else await sendGuestChat(text)
		} else {
			const other = others.value.find((o) => o.user === ping.user)
			if (!other) throw new Error(__("{0} has left.", [ping.name || nameOf(ping.user)]))
			// Answering someone who came over (#2165): my call starts with mic and camera off.
			if (!bubbles[other.user]?.encounter) await openBubble(other, { answer: ping.kind === "walkup" })
			const bubble = bubbles[other.user]
			if (!bubble?.encounter) throw new Error(bubble?.error || __("The chat could not be opened."))
			addMessage(bubble, await call(`${API}.send_encounter_message`, { encounter: bubble.encounter, text }))
		}
		ping.replies = [...(ping.replies || []), text]
		done(true)
	} catch (e) {
		toast({ title: errorText(e) || e.message || __("The message could not be sent."), icon: "alert-circle" })
		done(false)
	}
}

/** From a ping: back to the map; the chat with that person opens if they are still there. */
function openFromPing(ping) {
	dropPing(ping.id)
	emit("back-to-map")
	const other = others.value.find((o) => o.user === ping.user)
	if (!other) return
	nextTick(() => {
		if (bubbles[other.user]) focusBubble(other.user)
		else if (distanceTo(other) < PART_DISTANCE) openBubble(other, { focus: true, answer: ping.kind === "walkup" })
	})
}

// Back on the map: the pings are seen.
watch(
	() => props.cockpitOpen,
	(open) => {
		if (!open) {
			pings.value = []
			// My Day and my timer may have changed in there.
			timerMenu.value?.reload()
			todayMenu.value?.reload()
		}
		nearMe.clear()
	}
)

const round = (value) => Math.round(value * 100) / 100

const SOCKET_EVENTS = [
	["ophice_area_message", onMeetingMessage],
	["ophice_guest_chat", onMeetingMessage],
	["ophice_presence", upsertOther],
	["ophice_move", onRemoteMove],
	["ophice_pin", upsertPin],
	["ophice_pin_removed", onPinRemoved],
	["ophice_flag", upsertFlag],
	["ophice_flag_removed", (message) => (flags.value = flags.value.filter((f) => f.user !== message?.user))],
	["ophice_leave", onRemoteLeave],
	["ophice_message", onEncounterMessage],
	["ophice_encounter_started", onEncounterStarted],
	["ophice_areas", (message) => setAreas(message?.areas)],
	// Also where I may build or move now: someone may have made me an owner or team member.
	["ophice_spaces", (message) => ((spaces.value = message?.spaces || []), reloadSpaces())],
	["ophice_fog", (message) => fog.onSpace(message)],
	["ophice_status", (message) => (onRemoteStatus(message), peopleChanged())],
	["ophice_leave", peopleChanged],
	["ophice_encounter_started", peopleChanged],
	[
		"ophice_background",
		(message) => {
			background.value = message?.url || ""
			// Not while I'm dragging the sliders myself (my own echo would jump back).
			if (!layoutTimer) backgroundLayout.value = message?.layout || { ...FITTED }
			if (message?.ratio) backgroundRatio.value = message.ratio
			if (!background.value) adjustingBackground.value = false
		},
	],
	// The grid grew or shrank (#2089): the same for everyone, my chip stays on it.
	[
		"ophice_grid",
		(message) => {
			if (!me.value || !message?.cols) return
			me.value.cols = message.cols
			me.value.rows = message.rows
			moveTo(me.value.x, me.value.y)
		},
	],
	...NOTICE_EVENTS,
	// Rejoin after a lost connection: the others may have moved meanwhile.
	["connect", () => (heartbeat(), refreshOthers())],
]

function blocked(x, y) {
	// In the air nothing blocks: that is the point of jumping.
	if (jump || flying.value) return false
	return others.value.some((o) => !o.offline && Math.hypot(o.x - x, o.y - y) < MIN_DISTANCE)
}

/** Where my chip comes to rest after a stop along `dir`: off other chips, inside the space it stopped in. */
function restSpot(dir) {
	const home = areaAt(me.value)?.name
	const { x, y } = slideOff(me.value, dir, others.value, MIN_DISTANCE, {
		...gridSize(),
		keep: (spot) => areaAt(spot)?.name === home,
	})
	return [x, y]
}

/**
 * A stop on top of someone: my chip slides on along the way it walked until it covers nobody, so
 * no chip hides another (#2356). Walking over them is fine; only where it comes to rest counts.
 */
function restOffOthers(dir = lastDir) {
	if (!me.value || !blocked(me.value.x, me.value.y)) return
	moveTo(...restSpot(dir))
	camera().followChip(me.value.x, me.value.y)
	scheduleSave()
	queueMove()
	checkEncounters()
	leaveMeetingIfOutside()
}

// --- Jump (Space): a short hop forward that passes over other chips.

const JUMP_MS = 420
const JUMP_DISTANCE = 2 // tiles, in the direction walked (or last walked)
const jumping = ref(false)
const doubleJumped = ref(false)
// Space still held when the jump lands: hovering with wings, over everyone, until it's let go.
const flying = ref(false)

// --- Fog of war (#2090): places I have not been to stay covered. Walking clears the ground around
// my chip, stepping into a space or area all of it; a flight only where it lands.

const FOG_API = "phamos.api.ophice_fog"
const ownLand = computed(() => spaces.value.filter((s) => s.space_type !== "Office" && s.owners?.some((o) => o.user === me.value?.user)))
const fog = useFog({
	me: () => me.value,
	// My own spaces; my team's come clear from the server.
	home: () => ownLand.value,
	spaces: () => spaces.value,
	areas: () => areas.value,
	airborne: () => flying.value,
	send: (blocks) => call(`${FOG_API}.clear_fog`, { blocks: JSON.stringify(blocks) }),
})
// Not while I change the map or pick the spot for my space: there I need to see all of it.
const foggy = computed(() => fog.active.value && !editingAreas.value && !adjustingBackground.value && !claimSpot.value)
const shownSpaces = computed(() => (foggy.value ? spaces.value.filter(fog.shows) : spaces.value))
const shownAreas = computed(() => (foggy.value ? areas.value.filter(fog.shows) : areas.value))
// People (#2485): whom I have met I see everywhere, also in the fog, and their flag. Anyone else only
// inside my circle, or in the same area as me (there we meet and talk). Their chips stay in `others`,
// so chats and walking around them work as ever.
const shownOthers = computed(() => {
	if (!fog.active.value) return others.value
	const mine = me.value && areaAt(me.value)
	return others.value.filter((o) => fog.sees(o) || (mine && areaAt(o)?.name === mine.name))
})
const shownFlags = computed(() => (fog.active.value ? flags.value.filter((f) => f.user === me.value?.user || fog.knows(f.user)) : flags.value))
// How many people are in a space I have not cleared is not mine to know yet.
const shownFarTiles = computed(() =>
	foggy.value ? farTiles.value.filter(fog.shows).map((s) => (fog.isAllClear(s) ? s : { ...s, people: null })) : farTiles.value
)
/** "Lift the fog" in my menu: the whole map, or back to how far I got. */
async function setFogLifted(on) {
	// What I cleared until now is kept first: lifted, the server takes nothing.
	if (on) await fog.flush()
	fog.lifted.value = on
	try {
		await call(`${FOG_API}.set_fog_lifted`, { lifted: on ? 1 : 0 })
	} catch (e) {
		fog.lifted.value = !on
		notify.error(errorText(e) || __("The setting could not be saved."))
	}
}

// Walked into a channel space (PM, 2026-12-19): the chat opens after the same pause as a stop next to
// someone (the encounter delay, Cockpit Settings), so walking through one opens nothing.
// Then the cursor goes into it, unless I am typing elsewhere.
const channelFocus = ref(0)
// The channel space whose chat is open, or null.
const channelOpen = ref(null)
// Closed with Esc: stays closed until I walk out of that space.
let channelClosed = null
function closeChannelChat() {
	channelClosed = channelOpen.value
	channelOpen.value = null
	channelChats.closeThread()
}
const channelStop = stopTimer(
	() => {
		const space = myChannelSpace.value?.name
		if (!space) return
		channelOpen.value = space
		if (!isTyping(document.activeElement)) nextTick(() => channelFocus.value++)
	},
	standing,
	() => encounterDelay
)
watch(
	() => [myChannelSpace.value?.name || null, heldCount.value, Boolean(walkTarget.value), Boolean(flying.value)],
	([space, keys, walking, flies]) => {
		// Out of it, or into another one: its chat closes (walking on inside keeps it open).
		if (channelOpen.value && channelOpen.value !== space) channelOpen.value = null
		if (channelClosed && channelClosed !== space) channelClosed = null
		if (!space || keys || walking || flies || space === channelClosed) return channelStop.cancel()
		if (channelOpen.value !== space) channelStop.stopped()
	}
)
onBeforeUnmount(() => channelStop.cancel())
let spaceHeld = false
let jump = null // { dir: [x, y], left: tiles still to cover, doubled }
let lastDir = [1, 0]

function startJump() {
	if (jump || lifting || !me.value) return
	jump = { dir: lastDir, left: JUMP_DISTANCE, doubled: false }
	jumping.value = true
	doubleJumped.value = false
	if (!frame) {
		lastTime = performance.now()
		frame = requestAnimationFrame(tick)
	}
}

/** Space again in the air: a second hop, as far again, from where the chip is now. */
function doubleJump() {
	jump.left += JUMP_DISTANCE
	jump.doubled = true
	doubleJumped.value = true
}

/** Back on the ground: slide on until no chip is underneath, then as after a walk. */
function land(dir = lastDir) {
	flying.value = false
	// Landed on someone: a little further along, up to 3 tiles.
	moveTo(...restSpot(dir))
	scheduleSave()
	queueMove()
	checkEncounters()
	leaveMeetingIfOutside()
	if (!held.size) chatOnStop()
}

/** The jump's share of this frame's movement; then hover (Space held) or land. */
function jumpStep(dt) {
	const step = Math.min(jump.left, (JUMP_DISTANCE * dt * 1000) / JUMP_MS)
	jump.left -= step
	const [dx, dy] = jump.dir
	moveTo(me.value.x + dx * step, me.value.y + dy * step)
	if (jump.left > 1e-6) return
	const dir = jump.dir
	jump = null
	jumping.value = false
	doubleJumped.value = false
	if (spaceHeld) flying.value = true
	else land(dir)
}

function moveTo(x, y) {
	const to = { x: Math.max(0, Math.min(me.value.cols - 1, x)), y: Math.max(0, Math.min(me.value.rows - 1, y)) }
	// Areas closed to me (#2442) are walls: the chip stops at their edge or slides along it.
	const spot = throughWalls(walls.value, me.value, to)
	me.value.x = spot.x
	me.value.y = spot.y
}


function tick(now) {
	let dt = Math.min(0.05, (now - lastTime) / 1000)
	lastTime = now
	const keys = new Set([...held, ...tapped])
	// Only taps this frame: give them a visible step.
	if (!held.size && tapped.size) dt = TAP_SECONDS
	tapped.clear()
	let dx = 0
	let dy = 0
	for (const key of keys) {
		dx += DIRECTIONS[key][0]
		dy += DIRECTIONS[key][1]
	}
	if (lifting) stopWalk()
	if ((!keys.size && !jump && !walkTarget.value) || !me.value || lifting) {
		frame = null
		moving.value = false
		if (sendTimer) sendMove()
		return
	}
	const length = Math.hypot(dx, dy)
	if (length) lastDir = [dx / length, dy / length]
	if (jump) {
		moving.value = true
		jumpStep(dt)
		camera().followChip(me.value.x, me.value.y, { dt })
		scheduleSave()
		queueMove()
		checkEncounters()
		leaveMeetingIfOutside()
	}
	if (length && !jump) {
		// Diagonal moves are not faster than straight ones.
		const step = ((shift ? SHIFT_SPEED : SPEED) * dt) / length
		const maxX = me.value.cols - 1
		const maxY = me.value.rows - 1
		moving.value = true
		// No edge (PM, 2026-11-22): walking off one side brings me back on the opposite side.
		const rawX = me.value.x + dx * step
		const rawY = me.value.y + dy * step
		const x = rawX < 0 ? maxX : rawX > maxX ? 0 : rawX
		const y = rawY < 0 ? maxY : rawY > maxY ? 0 : rawY
		const wrapped = x !== rawX || y !== rawY
		// Other chips are no obstacle (#2356): walk over them. Closed areas are (#2442).
		// A wrap into a wall does not happen: the chip stays at the edge.
		const spot = wrapped && inWall(walls.value, x, y) ? { x: me.value.x, y: me.value.y } : throughWalls(walls.value, me.value, { x, y })
		me.value.x = spot.x
		me.value.y = spot.y
		// The view follows my chip near its edge (#2089); after a wrap it jumps to the other side.
		if (wrapped) camera().place(me.value.x, me.value.y)
		else camera().followChip(me.value.x, me.value.y, { dt })
		scheduleSave()
		queueMove()
		checkEncounters()
		leaveMeetingIfOutside()
	}
	if (walkTarget.value && !length && !jump) walkFrame(dt)
	frame = requestAnimationFrame(tick)
}

/** One frame of a walk to the right-clicked spot (#2311): like the keys, then as after a key walk. */
function walkFrame(dt) {
	const target = walkTarget.value
	const distance = Math.hypot(target.x - me.value.x, target.y - me.value.y)
	if (distance) lastDir = [(target.x - me.value.x) / distance, (target.y - me.value.y) / distance]
	// Other chips are no obstacle (#2356): the walk goes over them.
	const result = walkStep(me.value, target, (walkRun ? SHIFT_SPEED : SPEED) * dt)
	moving.value = !result.arrived
	const before = { x: me.value.x, y: me.value.y }
	moveTo(result.x, result.y)
	// Ran into a closed area (#2442): the walk ends at its wall.
	if (!result.arrived && me.value.x === before.x && me.value.y === before.y) result.arrived = true
	camera().followChip(me.value.x, me.value.y, { dt })
	scheduleSave()
	queueMove()
	checkEncounters()
	leaveMeetingIfOutside()
	if (!result.arrived) return
	// Arrived: a stop, as when the keys are let go.
	walkTarget.value = null
	moving.value = false
	restOffOthers()
	chatOnStop()
}

function scheduleSave() {
	clearTimeout(saveTimer)
	saveTimer = setTimeout(save, SAVE_AFTER_MS)
}

async function save() {
	saveTimer = null
	if (!me.value) return
	const x = round(me.value.x)
	const y = round(me.value.y)
	if (saved && saved.x === x && saved.y === y) return
	try {
		await call(`${API}.save_my_position`, { x, y })
		saved = { x, y }
	} catch {
		// The next move tries again; the chip stays where the user put it meanwhile.
	}
}

let resizeObserver = null
let heartbeatTimer = null
function measure() {
	const el = stage.value
	if (!el) return
	view.width = el.clientWidth
	view.height = el.clientHeight
}

onMounted(async () => {
	channelChats.start()
	selectionChat.start()
	measure()
	resizeObserver = new ResizeObserver(measure)
	if (stage.value) resizeObserver.observe(stage.value)
	window.addEventListener("keydown", onKeydown)
	window.addEventListener("keydown", unlockAudio, { capture: true })
	window.addEventListener("pointerdown", unlockAudio, { capture: true })
	window.addEventListener("keyup", onKeyup)
	window.addEventListener("blur", releaseAll)
	window.addEventListener("pagehide", leaveOnPagehide)
	try {
		const data = await call(`${API}.get_space`)
		me.value = data.me
		// Came in (first visit of the day, or back after a while): beamed in at the start space.
		if (data.beam_in) playBeam(data.me.user)
		// The view starts on my chip (#2089).
		nextTick(() => mainCam.place(me.value.x, me.value.y))
		saved = { x: me.value.x, y: me.value.y }
		presenceTtlMs = (data.presence_ttl || 45) * 1000
		background.value = data.background || ""
		backgroundLayout.value = data.background_layout || { ...FITTED }
		backgroundRatio.value = data.background_ratio || 0
		setAreas(data.areas)
		spaces.value = data.spaces || []
		spaceSizes.value = data.space_sizes || {}
		buildableSpaces.value = data.buildable_spaces || []
		movableSpaces.value = data.movable_spaces || []
		canClaimSpace.value = Boolean(data.can_claim_space)
		// The regions the areas and chips are of (#2432); the view asks for more once it is drawn.
		regionSize = data.region_size || regionSize
		loadedRegions.value = data.regions || null
		canEditMap.value = Boolean(data.can_edit_map)
		autoCockpit.value = data.auto_cockpit !== false
		encounterDelay = encounterDelayMs(data.encounter_delay)
		nameToGuests.value = Boolean(data.name_to_guests)
		timerReminders.value = data.timer_reminders !== false
		showsCalendars.value = Boolean(data.calendars)
		groupCalendars.value = data.group_calendars || {}
		guestsOpenFloor.value = Boolean(data.guests_open_floor)
		for (const notice of data.notices || []) upsertNotice(notice)
		pins.value = data.pins || []
		flags.value = data.flags || []
		flagLook.value = data.flag_look || flagLook.value
		for (const chip of data.others || []) upsertOther(chip)
		fog.start(data.fog)
	} catch (e) {
		error.value = __("Ophice could not be loaded.")
		return
	}
	checkEncounters()
	for (const [event, handler] of SOCKET_EVENTS) socket?.on?.(event, handler)
	heartbeat()
	heartbeatTimer = setInterval(heartbeat, HEARTBEAT_MS)
	loadPeople()
	peopleTimer = setInterval(loadPeople, PEOPLE_REFRESH_MS)
	loadBatchNotices()
	loadCockpits()
	startPhriend()
})

// --- Phriend on the map (#2053, PM 2026-11-22): not the floating ball of the cockpits, but standing
// on the place a map editor gave it (a space of the kind Phriend), a little bigger than a person.
// It is the real Phriend (report a problem, the reports here, its menu); Ophice only pins it there.
// Hidden while editing spaces (it would cover its own place), while a cockpit is open (the
// cockpit has its own Phriend) and when its place is off screen.

let phriend = null
let phriendTimer = null
// Phriend's width next to a person's chip (one tile): "slightly bigger".
const PHRIEND_TILES = 1.25

function startPhriend() {
	phriend = mountPhriend(router, () => __("Ophice"), socket, { pinned: true })
	if (!phriend?.ball) return
	pinPhriend()
	phriendTimer = setInterval(pinPhriend, 200)
}

function pinPhriend() {
	const ball = phriend?.ball
	if (!ball) return
	const anchor = document.querySelector("[data-phriend-anchor]")
	if (!anchor || props.cockpitOpen || editingAreas.value) return ball.pin(null)
	const spot = anchor.getBoundingClientRect()
	const box = stage.value?.getBoundingClientRect()
	const onScreen =
		spot.width > 0 && box && spot.right > box.left && spot.left < box.right && spot.bottom > box.top && spot.top < box.bottom
	if (!onScreen) return ball.pin(null)
	const size = Math.max(28, spot.width * PHRIEND_TILES)
	const height = (size * 76) / 64
	// The head on the middle of the place, the legs below it, like a chip.
	ball.pin({ left: spot.left + spot.width / 2 - size / 2, top: spot.top + spot.height / 2 - height * 0.42, size })
}

onBeforeUnmount(() => {
	pendingStop.cancel()
	clearInterval(phriendTimer)
	phriend?.ball?.pin(null)
	clearInterval(clockTimer)
	clearInterval(peopleTimer)
	clearTimeout(peopleSoon)
	window.removeEventListener("resize", onViewportResize)
	window.removeEventListener("keydown", onKeydown)
	window.removeEventListener("keydown", unlockAudio, { capture: true })
	window.removeEventListener("pointerdown", unlockAudio, { capture: true })
	encounterAlert.stop()
	window.removeEventListener("keyup", onKeyup)
	window.removeEventListener("blur", releaseAll)
	window.removeEventListener("pagehide", leaveOnPagehide)
	for (const [event, handler] of SOCKET_EVENTS) socket?.off?.(event, handler)
	clearInterval(heartbeatTimer)
	clearTimeout(batchNoticeTimer)
	clearInterval(nowTimer)
	clearTimeout(sendTimer)
	for (const timer of movingTimers.values()) clearTimeout(timer)
	// A flight still running would send moves after the leave (AI review of !1303).
	stopTravel()
	fog.flush()
	if (me.value) call(`${API}.leave`, { x: round(me.value.x), y: round(me.value.y) }).catch(() => {})
	if (frame) cancelAnimationFrame(frame)
	resizeObserver?.disconnect()
	if (saveTimer) {
		clearTimeout(saveTimer)
		save()
	}
})
</script>

<style scoped>
/* The bars at the top while building or claiming (#2436, #2437): between the search (16rem) and
   the menus at the right, never under them. */
.ophice-edit-bar {
	--bar-left: calc(var(--ophice-left-inset) * 2 + 16rem);
	--bar-right: calc(var(--ophice-right-inset) + var(--ophice-today-width));
	left: var(--bar-left);
	right: var(--bar-right);
	margin-inline: auto;
	width: max-content;
	max-width: calc(100% - var(--bar-left) - var(--bar-right));
}
@media (max-width: 799px) {
	/* No room beside the search: below it. */
	.ophice-edit-bar {
		--bar-left: var(--ophice-left-inset);
		--bar-right: var(--ophice-right-inset);
		top: 3.75rem;
	}
	/* Beside its buttons the hint would be a column of single words. */
	.ophice-edit-hint {
		display: none;
	}
}
/* The chat column's resize edge (#2414): shows on hover. */
.meeting-column-resize {
	border-radius: 9999px;
}
.meeting-column-resize:hover {
	background: rgba(148, 163, 184, 0.45);
}
/* Grid lines from the theme's outline token, so they follow light and dark mode. Only while
   areas are edited (#2067), in half tiles: the step areas snap to. */
.ophice-grid {
	--grid-cell: calc(var(--tile) / 2);
	--grid-lines: linear-gradient(to right, var(--outline-gray-2) 1px, transparent 1px),
		linear-gradient(to bottom, var(--outline-gray-2) 1px, transparent 1px);
}
/* The floor between spaces (#2433): a light pattern where no image lies. */
.ophice-grid--plain {
	background-image: radial-gradient(circle, var(--outline-gray-2) 1px, transparent 1.5px);
	background-size: calc(var(--tile) * 2) calc(var(--tile) * 2);
}
/* The far level (#2433): one tile per space; no chips, no flags, no notices on the map. */
.ophice-grid--far .ophice-chip {
	display: none;
}
.ophice-grid--lines {
	background-image: var(--grid-lines);
	background-size: var(--grid-cell) var(--grid-cell);
}
/* The camera (#2089): the canvas moves by transform only; after a drag or scroll past the edge it
   springs back with a small overshoot (the bounce). */
.ophice-viewport {
	touch-action: none;
}
.ophice-canvas {
	will-change: transform;
}
.ophice-canvas--dragging {
	cursor: grabbing;
}
.ophice-canvas--spring {
	transition: transform 380ms cubic-bezier(0.34, 1.56, 0.64, 1);
}
@media (prefers-reduced-motion: reduce) {
	.ophice-canvas--spring {
		transition-duration: 1ms;
	}
}
/* Space chat notices (#2091): a small icon at the space; it pulses until opened once. */
.ophice-notice-icon {
	box-shadow: 0 0 0 2px #fff, 0 2px 6px rgba(0, 0, 0, 0.35);
}
.ophice-notice-icon--new {
	animation: ophice-notice-pulse 1.6s ease-out 3;
}
@keyframes ophice-notice-pulse {
	0% { box-shadow: 0 0 0 2px #fff, 0 0 0 2px rgba(239, 68, 68, 0.6); }
	70% { box-shadow: 0 0 0 2px #fff, 0 0 0 12px rgba(239, 68, 68, 0); }
	100% { box-shadow: 0 0 0 2px #fff, 0 0 0 2px rgba(239, 68, 68, 0); }
}
@media (prefers-reduced-motion: reduce) {
	.ophice-notice-icon--new {
		animation: none;
	}
}
/* "Double-click to switch" on small maps (#2091): a faint watermark. */
.ophice-switch-hint {
	font-size: 11px;
	font-weight: 600;
	letter-spacing: 0.03em;
	color: rgba(255, 255, 255, 0.85);
	text-shadow: 0 1px 3px rgba(0, 0, 0, 0.7);
	opacity: 0.75;
}
.ophice-zoom__button {
	display: flex;
	align-items: center;
	justify-content: center;
	min-width: 1.5rem;
	height: 1.5rem;
	border-radius: 0.375rem;
	color: var(--ink-gray-7);
}
.ophice-zoom__button:hover {
	background: var(--surface-gray-2);
	color: var(--ink-gray-9);
}
.ophice-chip {
	top: 0;
	left: 0;
	will-change: transform;
}
/* The middle level of detail (#2431): a chip is a dot in the person's colour (width: dotPx). */
.ophice-dot {
	/* The chip may be only 2 px wide here: the dot keeps its size and stays round. */
	flex: none;
	aspect-ratio: 1;
	border-radius: 999px;
	background: hsl(var(--ring-hue, 210) 65% 45%);
	box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.9);
}
.ophice-dot--me {
	box-shadow: 0 0 0 2px #fff, 0 0 0 3px hsl(var(--ring-hue, 210) 65% 35%);
}
.ophice-dot--offline {
	background: var(--ink-gray-4);
}
.ophice-dot--picked {
	box-shadow: 0 0 0 2px #fff, 0 0 0 4px var(--ink-blue-3, #3b82f6);
}
/* Switching levels: the map fades in once, 150 ms. */
.ophice-grid--fade {
	animation: ophice-detail-in 150ms ease-out;
}
@keyframes ophice-detail-in {
	from { opacity: 0.4; }
}
@media (prefers-reduced-motion: reduce) {
	.ophice-grid--fade {
		animation: none;
	}
}
/* Beam-in (#2072): a column of light comes down onto the spot, the chip drops in and the light
   fades. Compositor-only (opacity and transform). */
.ophice-beam {
	position: absolute;
	bottom: 30%;
	left: 50%;
	width: 70%;
	height: 900%;
	pointer-events: none;
	border-radius: 999px 999px 40% 40%;
	background: linear-gradient(to top, rgba(255, 255, 255, 0.95), rgba(186, 230, 253, 0.7) 35%, rgba(186, 230, 253, 0));
	box-shadow: 0 0 24px 8px rgba(186, 230, 253, 0.55);
	transform-origin: bottom center;
	animation: ophice-beam 1600ms ease-out forwards;
}
@keyframes ophice-beam {
	0% { opacity: 0; transform: translateX(-50%) scaleX(0.2) scaleY(0.3); }
	20% { opacity: 1; transform: translateX(-50%) scaleX(1) scaleY(1); }
	65% { opacity: 0.9; transform: translateX(-50%) scaleX(0.8) scaleY(1); }
	100% { opacity: 0; transform: translateX(-50%) scaleX(0.1) scaleY(1); }
}
.ophice-beam-drop {
	animation: ophice-beam-drop 1100ms cubic-bezier(0.25, 1.4, 0.5, 1) 250ms both;
}
@keyframes ophice-beam-drop {
	0% { opacity: 0; transform: translateY(-160%) scale(calc(var(--chip-scale) * 0.4)); }
	60% { opacity: 1; transform: translateY(6%) scale(calc(var(--chip-scale) * 1.08)); }
	100% { opacity: 1; transform: translateY(0) scale(var(--chip-scale)); }
}
@media (prefers-reduced-motion: reduce) {
	.ophice-beam,
	.ophice-beam-drop {
		animation-duration: 1ms;
	}
}
/* Lifted out of a meeting space: the outer box carries the chip over the border (after the
   lift, before the set-down), the inner one rises, holds and settles with a soft squash; the
   shadow stays on the ground and shrinks while the chip is up. Compositor-only. */
.ophice-chip--lift.ophice-chip--lift {
	transition: transform 520ms cubic-bezier(0.45, 0, 0.35, 1) 200ms;
}
.ophice-lift {
	transform-origin: 50% 100%;
	animation: ophice-lift 900ms linear both;
}
@keyframes ophice-lift {
	0% { transform: translateY(0) scale(var(--chip-scale)); animation-timing-function: ease-out; }
	22% { transform: translateY(-45%) scale(calc(var(--chip-scale) * 1.12)); }
	52% { transform: translateY(-60%) scale(calc(var(--chip-scale) * 1.12)); }
	80% { transform: translateY(-8%) scale(calc(var(--chip-scale) * 1.04)); animation-timing-function: ease-in; }
	90% { transform: translateY(0) scale(calc(var(--chip-scale) * 1.06), calc(var(--chip-scale) * 0.9)); animation-timing-function: ease-out; }
	100% { transform: translateY(0) scale(var(--chip-scale)); }
}
.ophice-lift-shadow {
	position: absolute;
	bottom: 4%;
	left: 50%;
	width: 60%;
	height: 14%;
	pointer-events: none;
	border-radius: 50%;
	background: rgba(0, 0, 0, 0.28);
	animation: ophice-lift-shadow 900ms ease-in-out both;
}
@keyframes ophice-lift-shadow {
	0% { opacity: 0.8; transform: translateX(-50%) scale(1); }
	22%, 80% { opacity: 0.35; transform: translateX(-50%) scale(0.55); }
	90% { opacity: 0.9; transform: translateX(-50%) scale(1.1); }
	100% { opacity: 0; transform: translateX(-50%) scale(1); }
}
@media (prefers-reduced-motion: reduce) {
	.ophice-chip--lift.ophice-chip--lift {
		transition: none;
	}
	.ophice-lift,
	.ophice-lift-shadow {
		animation-duration: 1ms;
	}
}
/* Perimeters: a circle per chip, stronger for my own, green when touching another. A light edge
   with a thin dark outline keeps it visible on any background image, light or dark. */
.ophice-perimeter {
	top: 0;
	left: 0;
	border: 2px dashed rgba(255, 255, 255, 0.85);
	box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.35), inset 0 0 0 1px rgba(0, 0, 0, 0.35);
	background: rgba(255, 255, 255, 0.14);
	transition: background-color 150ms, border-color 150ms;
	will-change: transform;
}
.ophice-perimeter--me {
	border-color: rgba(96, 165, 250, 0.95);
	background: rgba(59, 130, 246, 0.18);
}
.ophice-perimeter--contact {
	border-style: solid;
	border-color: rgba(74, 222, 128, 0.95);
	background: rgba(34, 197, 94, 0.24);
}
/* Other chips arrive about 8 times a second: glide between the updates. Their transform is in
   tiles (atTile), so zooming starts no glide. */
.ophice-chip--remote {
	transition: transform 130ms linear;
}
@media (prefers-reduced-motion: reduce) {
	.ophice-chip--remote {
		transition: none;
	}
}
/* Finding people (PM, 2026-11-22): the glow when picked, the ring while selected. */
.ophice-glow {
	position: absolute;
	inset: -70%;
	z-index: -1;
	border-radius: 9999px;
	pointer-events: none;
	background: radial-gradient(circle, rgb(253 224 71 / 0.85) 0%, rgb(250 204 21 / 0.45) 38%, transparent 68%);
	animation: ophice-glow 2000ms ease-out forwards;
}
@keyframes ophice-glow {
	0% { opacity: 0; transform: scale(0.5); }
	15% { opacity: 1; transform: scale(1.1); }
	40% { transform: scale(0.92); }
	65% { opacity: 1; transform: scale(1.06); }
	100% { opacity: 0; transform: scale(1.2); }
}
.ophice-picked {
	position: absolute;
	inset: -3px;
	z-index: -1;
	border-radius: 9999px;
	pointer-events: none;
	box-shadow: 0 0 0 2px #3b82f6, 0 0 12px 3px rgb(59 130 246 / 0.5);
}
/* At the edge of the view: where someone (or a meeting point) is, off the visible map. */
/* The markers' own layer, a point without size: their levels count only among themselves. */
.ophice-edges {
	z-index: calc(var(--ophice-z-map-overlay) + 5);
}
/* Placed on the edge and sized by distance; the button inside pulses on its own. */
.ophice-edge-at {
	z-index: var(--level);
	width: 36px;
	height: 36px;
	margin: -18px 0 0 -18px;
	transition: transform 200ms ease-out;
}
/* Neighbours overlap a little: the one I point at comes to the front, above every level. */
.ophice-edge-at:hover,
.ophice-edge-at:focus-within {
	z-index: 10000;
}
/* Everyone: a quiet ring in their own colour. */
.ophice-edge {
	position: relative;
	width: 36px;
	height: 36px;
	display: flex;
	align-items: center;
	justify-content: center;
	border-radius: 9999px;
	background: var(--surface-white, #fff);
	color: hsl(var(--ring-hue) 80% 40%);
	opacity: 0.9;
	box-shadow: 0 0 0 2px hsl(var(--ring-hue) 80% 45%), 0 2px 6px rgb(0 0 0 / 0.3);
}
.ophice-edge:hover {
	opacity: 1;
}
/* Selected or just picked: glowing and pulsing. */
.ophice-edge--picked {
	color: #2563eb;
	opacity: 1;
	box-shadow: 0 0 0 2px #3b82f6, 0 0 16px 5px rgb(59 130 246 / 0.55);
	animation: ophice-edge 1400ms ease-in-out infinite;
}
.ophice-edge--pin {
	opacity: 1;
	animation: ophice-edge 1400ms ease-in-out infinite;
	color: hsl(var(--pin-hue) 80% 40%);
	box-shadow: 0 0 0 2px hsl(var(--pin-hue) 80% 45%), 0 0 16px 5px hsl(var(--pin-hue) 80% 50% / 0.55);
}
.ophice-edge__arrow {
	position: absolute;
	inset: -11px;
	pointer-events: none;
}
.ophice-edge__arrow::after {
	content: "";
	position: absolute;
	right: 0;
	top: 50%;
	margin-top: -6px;
	border-left: 9px solid hsl(var(--ring-hue) 80% 45%);
	border-top: 6px solid transparent;
	border-bottom: 6px solid transparent;
}
.ophice-edge--picked .ophice-edge__arrow::after {
	border-left-color: #3b82f6;
}
.ophice-edge--pin .ophice-edge__arrow::after {
	border-left-color: hsl(var(--pin-hue) 80% 45%);
}
.ophice-edge__face {
	display: flex;
	overflow: hidden;
	border-radius: 9999px;
}
@keyframes ophice-edge {
	50% { transform: scale(1.1); }
}
/* Walk with the right button (#2311): a ring on the ground where my chip walks to. */
.ophice-walk-ring::before {
	content: "";
	position: absolute;
	inset: 22%;
	border: 2px solid var(--text-ink-blue-3, #2563eb);
	border-radius: 9999px;
	transform: scaleY(0.55) translateY(55%);
	animation: ophice-walk-ring 900ms ease-out infinite;
}
@keyframes ophice-walk-ring {
	from { opacity: 1; scale: 0.6; }
	to { opacity: 0.25; scale: 1.15; }
}
@media (prefers-reduced-motion: reduce) {
	.ophice-walk-ring::before { animation: none; }
}
/* Meeting point: a bouncing pin with a little shadow and its label. */
.ophice-pin {
	z-index: 12;
	pointer-events: none;
}
.ophice-pin::before {
	content: "";
	position: absolute;
	left: 28%;
	right: 28%;
	top: 82%;
	height: 14%;
	border-radius: 50%;
	background: rgb(0 0 0 / 0.25);
}
.ophice-pin__icon {
	position: absolute;
	left: 10%;
	top: 0;
	width: 80%;
	height: 85%;
	pointer-events: auto;
	color: hsl(var(--pin-hue) 80% 45%);
	filter: drop-shadow(0 2px 3px rgb(0 0 0 / 0.35));
	animation: ophice-pin-bounce 1100ms ease-in-out infinite;
}
@keyframes ophice-pin-bounce {
	0%, 100% { transform: translateY(0); }
	50% { transform: translateY(-40%); }
}
.ophice-pin__label {
	position: absolute;
	left: 50%;
	top: 100%;
	transform: translateX(-50%);
	margin-top: 2px;
	padding: 1px 8px;
	border-radius: 9999px;
	white-space: nowrap;
	font-size: 11px;
	line-height: 16px;
	pointer-events: auto;
	background: hsl(var(--pin-hue) 70% 38%);
	color: #fff;
	box-shadow: 0 1px 4px rgb(0 0 0 / 0.3);
}
@media (prefers-reduced-motion: reduce) {
	.ophice-glow,
	.ophice-edge,
	.ophice-pin__icon {
		animation: none;
	}
}
/* The flag's placing hint (#2130): fades in the middle, fades in again small at the bottom left. */
.ophice-flag-hint-enter-active,
.ophice-flag-hint-leave-active {
	transition: opacity 250ms ease-out;
}
.ophice-flag-hint-enter-from,
.ophice-flag-hint-leave-to {
	opacity: 0;
}
</style>
