import { expect, test } from "vitest";
import { ApiError, friendlyError } from "./api";

test("friendlyError maps 404 and network failures to the same plain wording", () => {
  expect(friendlyError(new ApiError("Not Found", 404)))
    .toBe("Couldn't reach that part of the app. Restart the app and try again.");
  expect(friendlyError(new TypeError("Failed to fetch")))   // fetch rejected, no response
    .toBe("Couldn't reach that part of the app. Restart the app and try again.");
});

test("friendlyError maps 5xx to a generic server-side message", () => {
  expect(friendlyError(new ApiError("Internal Server Error", 500)))
    .toBe("Something went wrong on our side. Try again.");
});

test("friendlyError passes an already-plain 400/422 message through unchanged", () => {
  expect(friendlyError(new ApiError("The metric needs a name.", 400)))
    .toBe("The metric needs a name.");
  expect(friendlyError(new ApiError("Could not read that file.", 422)))
    .toBe("Could not read that file.");
});
